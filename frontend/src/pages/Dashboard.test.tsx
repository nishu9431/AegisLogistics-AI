import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { json, open, server, stock, summary } from "../test-server";

const tile = async (label: string) => (await screen.findByText(label)).parentElement!;
const slow = { timeout: 4000 }; // server problems are tried twice

test("the numbers come from the server", async () => {
  server();
  open("/", "viewer");
  expect(await tile("Supplies at risk")).toHaveTextContent("13of 64 may run out within 7 days; 9 critical");
  expect(await tile("Sites at risk")).toHaveTextContent("5");
  expect(await tile("Roads closed")).toHaveTextContent("2");
  expect(await tile("Shipments on the way")).toHaveTextContent("17");
  expect(await tile("Open alerts")).toHaveTextContent("3");
  expect(await tile("Time without stock")).toHaveTextContent("3.5%"); // 0.0345 is stored just above 3.45%
  expect(screen.getByText(/No plan for 1 Jan 2026 is approved yet/)).toBeVisible();
  const row = within(await screen.findByRole("table")).getAllByRole("row")[1]!;
  expect(row).toHaveTextContent(/Dunmarrow.*Fuel.*1,234.5 litre.*3.1 days.*91%.*Critical/);
});

test("an approved plan is shown as approved", async () => {
  server(undefined, { summary: { ...summary, plan_approved: true } });
  open("/", "planner");
  expect(await screen.findByText("A plan for 1 Jan 2026 is approved.")).toBeVisible();
});

test("only the 8 most urgent of the risky supplies are listed, in the server's order", async () => {
  const many = Array.from({ length: 12 }, (_, i) => stock({ site: `S${i}`, site_name: `Site ${i}` }));
  server(undefined, { stock: [...many, stock({ site_name: "Safe place", level: "ok", chance_7_days: 0.1 })] });
  open("/", "viewer");
  const rows = within(await screen.findByRole("table")).getAllByRole("row").slice(1);
  expect(rows.map((r) => within(r).getByRole("link").textContent)).toEqual(many.slice(0, 8).map((s) => s.site_name));
  expect(screen.getByText(/Showing 8 of 12/)).toBeVisible();
});

test("loading is shown until each answer arrives", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path === "/api/summary" ? new Promise<Response>((done) => (answer = done)) : undefined));
  open("/", "viewer");
  expect(await screen.findByText("Loading the main numbers…")).toBeVisible();
  expect(screen.queryByText("Supplies at risk")).toBeNull(); // no zeros or old numbers while waiting
  expect(await screen.findByRole("table")).toBeVisible(); // the other part does not wait
  answer(json(summary));
  expect(await tile("Supplies at risk")).toHaveTextContent("13");
  expect(screen.queryByText("Loading the main numbers…")).toBeNull();
});

test("an error shows no numbers, and trying again works", async () => {
  let broken = true;
  server((path) => (path === "/api/summary" && broken ? json({ detail: "The database is not available." }, 503) : undefined));
  const user = open("/", "viewer");
  const alert = await screen.findByRole("alert", undefined, slow);
  expect(alert).toHaveTextContent("Could not load the main numbers");
  expect(alert).toHaveTextContent("The database is not available.");
  expect(screen.queryByText("Supplies at risk")).toBeNull();
  broken = false;
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await tile("Supplies at risk")).toHaveTextContent("13");
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

test("nothing calculated yet is not shown as zero risk", async () => {
  server(undefined, { stock: [], summary: { ...summary, supplies: 0, supplies_at_risk: 0, supplies_critical: 0, sites_at_risk: 0, plan_day: null, stockout_share_last_30_days: null } });
  open("/", "viewer");
  expect(await tile("Supplies at risk")).toHaveTextContent("–Not calculated yet");
  expect(await tile("Time without stock")).toHaveTextContent("–");
  expect(screen.getByText("No plan has been calculated yet.")).toBeVisible();
  expect(await screen.findByText("Shortage risk has not been calculated yet")).toBeVisible();
});

test("no supply at risk says so", async () => {
  server(undefined, { stock: [stock({ level: "ok", chance_7_days: 0.2 })] });
  open("/", "viewer");
  expect(await screen.findByText("No supply is at risk")).toBeVisible();
});
