import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Role } from "../api/client";
import { job, json, open, plan, plans, server } from "../test-server";

const card = async (name: string) => (await screen.findByRole("heading", { level: 2, name })).closest("li")!;
const slow = { timeout: 5000 };
const posts = (calls: ReturnType<typeof server>) => calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body]);

test("the plans are compared, and the balanced one is opened first", async () => {
  server();
  open("/plans", "viewer");
  expect(await card("Lowest cost")).toHaveTextContent(/Plan 37.*Cost7,363.*without a supply2.34.*Trucks2.*Load6 t.*not sent1/);
  expect(await screen.findByRole("heading", { name: "Balanced plan (38)" })).toBeVisible();
  expect(screen.getByText("Brackmoor: every light truck is in use")).toBeVisible();
  expect(await screen.findByText("From Brackmoor: 2 trucks, 6 t")).toBeVisible();
  const [light, heavy] = screen.getAllByText(/^(Light|Heavy) truck$/).map((e) => e.closest("li")!);
  expect(light).toHaveTextContent("1,500 of 2,000 kg (75%)");
  expect(light).toHaveTextContent("Brackmoor → Larkholm → Brackmoor");
  expect(light).toHaveTextContent(/1,500 litre of water$/);
  expect(heavy).toHaveTextContent("2,500 litre of fuel to Dunmarrow"); // the site is named when there are two stops
  expect(screen.getByRole("link", { name: "Show on the map" })).toHaveAttribute("href", "/map?plan=38");
});

test("another plan can be opened, with its needs that are not sent", async () => {
  server();
  const user = open("/plans", "viewer");
  await user.click(within(await card("Lowest cost")).getByRole("button", { name: "Show details" }));
  expect(await screen.findByRole("heading", { name: "Lowest cost plan (37)" })).toBeVisible();
  expect(await screen.findByText("Dunmarrow: 120 litre of fuel")).toBeVisible();
});

test("a link to a replaced plan says so instead of silently showing another", async () => {
  server();
  open("/plans?plan=12", "viewer");
  expect(await screen.findByText(/Plan 12 is not one of the newest plans/)).toBeVisible();
});

test("loading, then no plans", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path === "/api/plans" ? new Promise<Response>((done) => (answer = done)) : undefined));
  open("/plans", "viewer");
  expect(await screen.findByText("Loading the plans…")).toBeVisible();
  answer(json([]));
  expect(await screen.findByText("There are no plans yet")).toBeVisible();
});

test("errors for the list and for the trucks can be tried again", async () => {
  let broken = true;
  server((path) => (path.startsWith("/api/plans") && broken ? json({ detail: "The database is not available." }, 503) : undefined));
  const user = open("/plans", "viewer");
  const alert = await screen.findByRole("alert", undefined, slow);
  expect(alert).toHaveTextContent("Could not load the plans");
  broken = false;
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("From Brackmoor: 2 trucks, 6 t")).toBeVisible();
});

// ---------- Roles and decisions ----------
test.each<[Role, boolean]>([["viewer", false], ["admin", false], ["planner", true]])("buttons for a %s: %s", async (role, allowed) => {
  server();
  open("/plans", role);
  await screen.findByText("From Brackmoor: 2 trucks, 6 t");
  for (const name of ["Approve", "Reject", "Calculate new plans"]) expect(screen.queryByRole("button", { name }) !== null).toBe(allowed);
});

test("approving needs a confirmation, is saved once, and closes the other plans for approval", async () => {
  const calls = server();
  const user = open("/plans", "planner");
  await user.click(await screen.findByRole("button", { name: "Approve" }));
  expect(screen.getByText(/Only one plan per day can be approved/)).toBeVisible();
  expect(posts(calls)).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Yes, approve" }));
  expect(await screen.findByText("Approved: Balanced plan (38).")).toHaveFocus();
  expect(posts(calls)).toEqual([["/api/plans/38/decision", '{"decision":"approved"}']]);
  await waitFor(async () => expect(await card("Balanced")).toHaveTextContent("✓ Approved"));
  expect(screen.getByText(/Approved by planner@example.com/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /Approve|Reject/ })).toBeNull();
  await user.click(within(await card("Lowest risk")).getByRole("button", { name: "Show details" }));
  expect(await screen.findByText(/Plan 38 is already approved for this day/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  expect(screen.getByRole("button", { name: "Reject" })).toBeVisible();
});

test("an approved plan stays first after new plans were calculated", async () => {
  server(undefined, { plans: [...plans().map((p) => ({ ...p, id: p.id + 10 })), plan({ id: 38, status: "approved", decided_by: "a@example.com", decided_at: "2026-01-01T08:00:00Z" })] });
  open("/plans", "planner");
  expect(await screen.findByRole("heading", { name: "Balanced plan (38)" })).toBeVisible();
  expect(screen.getAllByText(/^Plan \d+$/)).toHaveLength(4);
});

test("if another planner approved first, the server's reason is shown", async () => {
  server((path) => (path === "/api/plans/38/decision" ? json({ detail: "Another plan for this day is already approved." }, 409) : undefined));
  const user = open("/plans", "planner");
  await user.click(await screen.findByRole("button", { name: "Approve" }));
  await user.click(screen.getByRole("button", { name: "Yes, approve" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Another plan for this day is already approved.");
});

// ---------- Calculation ----------
test("a calculation is started once, followed, and then the new plans are loaded", async () => {
  let state: ReturnType<typeof job> | null = null;
  let fresh = false;
  const calls = server((path) => {
    if (path === "/api/jobs/plan") { state = job(); return json(state, 202); }
    if (path === "/api/jobs/latest") return json(state);
    if (path === "/api/plans" && fresh) return json([plan({ id: 41 })]);
    if (path === "/api/plans/41") return json({ ...plan({ id: 41 }), trips_detail: [], unmet: [] });
  });
  const user = open("/plans", "planner");
  await user.click(await screen.findByRole("button", { name: "Calculate new plans" }));
  expect(screen.getByText(/undecided plans are replaced/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Yes, calculate new plans" }));
  expect(await screen.findByText(/Calculating new plans….*by planner@example.com/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /alculate new plans/ })).toBeNull();
  fresh = true;
  state = job({ status: "done", finished_at: "2026-01-01T08:01:00Z", message: "ok" });
  expect(await screen.findByRole("heading", { name: "Balanced plan (41)" }, slow)).toBeVisible();
  expect(screen.getByText(/New plans were calculated/)).toBeVisible();
  expect(screen.queryByText(/calculation has started/)).toBeNull();
  expect(posts(calls)).toEqual([["/api/jobs/plan", ""]]);
});

test("a failed calculation shows the reason", async () => {
  server((path) => (path === "/api/jobs/latest" ? json(job({ status: "failed", message: "Earlier results were kept." })) : undefined));
  open("/plans", "viewer");
  expect(await screen.findByRole("alert")).toHaveTextContent("The calculation failed. Earlier results were kept.");
});

test("a second calculation at the same time is refused", async () => {
  server((path) => (path === "/api/jobs/plan" ? json({ detail: "A plan job is already running." }, 409) : undefined));
  const user = open("/plans", "planner");
  await user.click(await screen.findByRole("button", { name: "Calculate new plans" }));
  await user.click(screen.getByRole("button", { name: "Yes, calculate new plans" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("A plan job is already running.");
});
