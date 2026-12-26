import { screen, waitFor, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Role } from "../api/client";
import { advice, json, open, server } from "../test-server";

const three = () => [
  advice(),
  advice({ id: 2, kind: "replenish", severity: "warning", message: "Send 28 litre of water to Larkholm.", site: "F2", category: "water", plan_id: 38 }),
  advice({ id: 3, kind: "capacity", severity: "info", message: "Transport limits shape this plan.", site: null, category: null,
    evidence: { rule: "fully used", limits: ["Every heavy truck is in use"], tonnes_planned: 119 } }),
];
const cards = async () => (await screen.findAllByRole("heading", { level: 2 })).map((h) => h.textContent);
const card = async (text: string) => (await screen.findByRole("heading", { level: 2, name: text })).closest("li")!;
const DECISION = "/api/recommendations/1/decision";
const FUEL = "Dunmarrow: fuel has a 91% chance of running out.";

async function decide(user: UserEvent, word: "Accept" | "Reject") {
  await user.click(within(await card(FUEL)).getByRole("button", { name: word }));
  await user.click(screen.getByRole("button", { name: `Yes, ${word.toLowerCase()}` }));
}

// ---------- Evidence and filters ----------
test("each alert shows its numbers with units, and its rule", async () => {
  server(undefined, { advice: three() });
  open("/alerts", "viewer");
  const fuel = await card(FUEL);
  expect(fuel).toHaveTextContent("Chance of running out in 7 days91%");
  expect(fuel).toHaveTextContent("In stock1,234.5 litre");
  expect(fuel).toHaveTextContent("Stock lasts, at forecast use3.1 days");
  expect(fuel).toHaveTextContent("Rule: probability of 50% or more");
  expect(await card("Transport limits shape this plan.")).toHaveTextContent("Every heavy truck is in use");
});

test("weather evidence and unknown facts are readable too", async () => {
  server(undefined, { advice: [advice({ kind: "weather", message: "Road closed.", site: null, category: null, road: "R1-F2", evidence: {
    rule: "closed now", closed_at_last_report: true, highest_chance_next_3_days: 0.756, on_day: "2026-01-02", something_new: 5,
    sites_affected: [{ site: "F2", name: "Larkholm", cut_off: true, usual_km: 80, detour_km: null }, { site: "F1", name: "Dunmarrow", cut_off: false, usual_km: 60, detour_km: 95.5 }] } })] });
  open("/alerts", "viewer");
  const road = await card("Road closed.");
  for (const text of ["Closed at the last reportYes", "next 3 days76%", "On2 Jan 2026", "Larkholm: cut off", "Dunmarrow: 95.5 km instead of 60 km", "something new5", "Road R1-F2"])
    expect(road).toHaveTextContent(text);
});

test("filters work alone, together, and can be cleared", async () => {
  server(undefined, { advice: three() });
  const user = open("/alerts", "viewer");
  expect(await cards()).toHaveLength(3);
  await user.selectOptions(screen.getByLabelText("Level"), "Warning");
  expect(await cards()).toEqual(["Send 28 litre of water to Larkholm."]);
  expect(screen.getByText(/1 of 3 open alerts/)).toBeVisible();
  await user.selectOptions(screen.getByLabelText("Site"), "Dunmarrow");
  expect(screen.getByText("No alerts match these filters")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(await cards()).toHaveLength(3);
  await user.selectOptions(screen.getByLabelText("Type"), "Transport limits");
  expect(await cards()).toEqual(["Transport limits shape this plan."]);
  await user.selectOptions(screen.getByLabelText("Type"), "All types");
  await user.selectOptions(screen.getByLabelText("Supply"), "Water");
  expect(await cards()).toEqual(["Send 28 litre of water to Larkholm."]);
});

test("filters can come from a link, and an invalid status falls back to open", async () => {
  server(undefined, { advice: three() });
  open("/alerts?site=F1&status=nonsense", "viewer");
  expect(await cards()).toEqual([FUEL]);
  expect(screen.getByLabelText("Status")).toHaveValue("open");
});

test("a long list is shown 20 at a time", async () => {
  server(undefined, { advice: Array.from({ length: 25 }, (_, i) => advice({ id: i + 1 })) });
  const user = open("/alerts", "viewer");
  expect(await cards()).toHaveLength(20);
  await user.click(screen.getByRole("button", { name: "Show more (5 left)" }));
  expect(await cards()).toHaveLength(25);
});

// ---------- Loading, empty, errors ----------
test("loading, then an empty list", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path === "/api/recommendations" ? new Promise<Response>((done) => (answer = done)) : undefined));
  open("/alerts", "viewer");
  expect(await screen.findByText("Loading the alerts…")).toBeVisible();
  expect(screen.queryByText(/There are no/)).toBeNull();
  answer(json([]));
  expect(await screen.findByText("There are no open alerts")).toBeVisible();
});

test("a loading error can be tried again", async () => {
  let broken = true;
  server((path) => (path === "/api/recommendations" && broken ? new Response("", { status: 500 }) : undefined));
  const user = open("/alerts", "viewer");
  const alert = await screen.findByRole("alert", undefined, { timeout: 4000 });
  expect(alert).toHaveTextContent("Is the API running?");
  broken = false;
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await cards()).toEqual([FUEL]);
});

// ---------- Roles ----------
test.each<[Role, boolean]>([["viewer", false], ["admin", false], ["planner", true]])("decision buttons for a %s: %s", async (role, allowed) => {
  server();
  open("/alerts", role);
  const inside = within(await card(FUEL));
  for (const name of ["Accept", "Reject"]) expect(inside.queryByRole("button", { name }) !== null).toBe(allowed);
  expect(screen.queryByText(/Only planners can accept or reject them/) !== null).toBe(!allowed);
});

// ---------- Decisions ----------
test.each([["Accept", "accepted", "Accepted"], ["Reject", "rejected", "Rejected"]] as const)("%s is saved once, and the alert moves to its own list", async (word, value, label) => {
  const calls = server(undefined, { advice: three() });
  const user = open("/alerts", "planner");
  await decide(user, word);
  await waitFor(() => expect(screen.queryByRole("heading", { name: FUEL })).toBeNull());
  const notice = screen.getByText(`${label}: ${FUEL}`);
  expect(notice).toHaveFocus();
  expect(calls.filter((c) => c.method === "POST")).toEqual([{ path: DECISION, query: "", method: "POST", token: "Bearer token-planner", body: JSON.stringify({ decision: value }) }]);
  await user.selectOptions(screen.getByLabelText("Status"), label);
  const done = await card(FUEL);
  expect(done).toHaveTextContent(`${label} by planner@example.com`);
  expect(within(done).queryByRole("button")).toBeNull(); // a decision is final
});

test("nothing is sent before confirming, and cancel stops it", async () => {
  const calls = server();
  const user = open("/alerts", "planner");
  await user.click(within(await card(FUEL)).getByRole("button", { name: "Accept" }));
  expect(screen.getByText(/cannot be changed later/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("button", { name: "Accept" })).toBeVisible();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("while saving, a second click does nothing", async () => {
  let answer!: (r: Response) => void;
  const calls = server((path) => (path === DECISION ? new Promise<Response>((done) => (answer = done)) : undefined));
  const user = open("/alerts", "planner");
  await decide(user, "Accept");
  const saving = await screen.findByRole("button", { name: "Saving…" });
  expect(saving).toBeDisabled();
  await user.click(saving);
  expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  answer(json(advice({ status: "accepted" })));
  expect(await screen.findByText(`Accepted: ${FUEL}`)).toBeVisible();
});

test("if another planner was first, the reason is shown and the list is loaded again", async () => {
  let taken = false;
  server((path) => {
    if (path === DECISION) { taken = true; return json({ detail: "This recommendation is already rejected." }, 409); }
    if (path === "/api/recommendations" && taken) return json([]);
  });
  const user = open("/alerts", "planner");
  await decide(user, "Accept");
  expect(await screen.findByRole("alert")).toHaveTextContent("This recommendation is already rejected.");
  expect(await screen.findByText("There are no open alerts")).toBeVisible();
});

test("a planner who lost the role is refused, and the buttons disappear", async () => {
  let role = "planner";
  server((path) => {
    if (path === DECISION) { role = "viewer"; return json({ detail: "Only a planner can do this." }, 403); }
    if (path === "/api/auth/me") return json({ id: 1, email: "x@example.com", role, is_active: true });
  });
  const user = open("/alerts", "planner");
  await decide(user, "Accept");
  expect(await screen.findByRole("alert")).toHaveTextContent("Only a planner can do this.");
  await waitFor(() => expect(screen.queryByRole("button", { name: "Accept" })).toBeNull());
});

test("if no answer arrives, the page does not claim success or failure", async () => {
  server((path) => { if (path === DECISION) throw new TypeError("Failed to fetch"); return undefined; });
  const user = open("/alerts", "planner");
  await decide(user, "Reject");
  expect(await screen.findByRole("alert")).toHaveTextContent("It is not certain that this was saved.");
  expect(within(await card(FUEL)).getByRole("button", { name: "Reject" })).toBeEnabled();
});
