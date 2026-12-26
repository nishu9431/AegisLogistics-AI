import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { json, open, server, stock } from "../test-server";

const depot = stock({ site: "R1", site_name: "Brackmoor", site_kind: "regional", category: "water", category_name: "Water", on_hand: 76, in_transit: 187, capacity: 691,
  average_daily_use: 18.2333, days_of_supply: 4.2, chance_7_days: null, chance_15_days: null, chance_30_days: null, reorder_7_days: null, level: null });
const four = () => [
  stock(),
  stock({ site: "F2", site_name: "Larkholm", category: "water", category_name: "Water", level: "warning", chance_7_days: 0.6, days_of_supply: 5 }),
  stock({ category: "water", category_name: "Water", level: "ok", chance_7_days: 0.04, days_of_supply: 2 }),
  depot,
];
const rows = async () => within(await screen.findByRole("table")).getAllByRole("rowheader").map((h) => h.textContent);
const row = async (name: string) => (await screen.findByRole("rowheader", { name })).closest("tr")!;

test("every number of a stock is shown with its meaning", async () => {
  server(undefined, { stock: four() });
  open("/inventory", "viewer");
  expect(await row("Dunmarrow Fuel")).toHaveTextContent(/1,234.5 litre14% of capacity400.*3.1 days.*91%100%100%.*Critical.*3,000.*Forecast/);
  expect(within(await row("Dunmarrow Fuel")).getByRole("link")).toHaveAttribute("href", "/forecasts?site=F1&supply=fuel");
  expect(screen.getByText(/4 stocks, counted on 31 Dec 2025/)).toBeVisible();
});

test("a depot has no risk and no forecast, instead of a zero", async () => {
  server(undefined, { stock: four() });
  open("/inventory", "viewer");
  const brackmoor = await row("Brackmoor Water");
  expect(brackmoor).toHaveTextContent(/76 litre11% of capacity\+187 on the way.*4.2 days–––––$/);
  expect(within(brackmoor).queryByRole("link")).toBeNull();
});

test("filters work together, can be cleared, and can come from a link", async () => {
  server(undefined, { stock: four() });
  const user = open("/inventory?supply=water", "viewer");
  expect(await rows()).toEqual(["Larkholm Water", "Dunmarrow Water", "Brackmoor Water"]);
  await user.selectOptions(screen.getByLabelText("Site"), "Dunmarrow");
  expect(await rows()).toEqual(["Dunmarrow Water"]);
  expect(screen.getByText(/1 of 4 stocks/)).toBeVisible();
  await user.selectOptions(screen.getByLabelText("Risk in 7 days"), "Critical (80% or more)");
  expect(screen.getByText("No stock matches these filters")).toBeVisible();
  await user.click(screen.getAllByRole("button", { name: "Clear filters" })[0]!);
  expect(await rows()).toHaveLength(4);
  await user.selectOptions(screen.getByLabelText("Risk in 7 days"), "Not calculated (depots)");
  expect(await rows()).toEqual(["Brackmoor Water"]);
});

test("the order can be changed; the server's order comes first", async () => {
  server(undefined, { stock: four() });
  const user = open("/inventory?sort=nonsense", "viewer");
  expect((await rows())[0]).toBe("Dunmarrow Fuel");
  await user.selectOptions(screen.getByLabelText("Order"), "Shortest supply first");
  expect(await rows()).toEqual(["Dunmarrow Water", "Dunmarrow Fuel", "Brackmoor Water", "Larkholm Water"]);
  await user.selectOptions(screen.getByLabelText("Order"), "Site name");
  expect((await rows())[0]).toBe("Brackmoor Water");
});

test("loading, then no data", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path === "/api/inventory" ? new Promise<Response>((done) => (answer = done)) : undefined));
  open("/inventory", "viewer");
  expect(await screen.findByText("Loading the stock…")).toBeVisible();
  answer(json([]));
  expect(await screen.findByText("There is no stock data yet")).toBeVisible();
});

test("an error can be tried again", async () => {
  let broken = true;
  server((path) => (path === "/api/inventory" && broken ? json({ detail: "The database is not available." }, 503) : undefined));
  const user = open("/inventory", "viewer");
  const alert = await screen.findByRole("alert", undefined, { timeout: 4000 });
  expect(alert).toHaveTextContent("The database is not available.");
  broken = false;
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await rows()).toHaveLength(1);
});
