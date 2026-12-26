import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { forecast, json, open, server } from "../test-server";
import { chartDays } from "./forecast-data";

const first = { timeout: 8000 }; // the chart library is loaded on first use
const asked = (calls: ReturnType<typeof server>) => calls.filter((c) => c.path.startsWith("/api/forecasts")).map((c) => c.path.slice(15) + c.query);

test("history and forecast are joined without mixing them", () => {
  expect(chartDays(forecast("F1", "fuel"))).toEqual([
    { day: "2025-12-30", used: 2075 },
    { day: "2025-12-31", used: 900, short: 900 },
    { day: "2026-01-01", middle: 2523.24, range: [1969.86, 3239.88] },
    { day: "2026-01-02", middle: 7.31, range: [5.25, 9] },
  ]);
});

test("totals, chart name, table and origin are shown", async () => {
  server();
  const user = open("/forecasts?site=F1&supply=fuel", "viewer");
  const week = (await screen.findByText("Next 7 days", undefined, first)).parentElement!;
  expect(week).toHaveTextContent("17,501 litrelikely 14,538 to 21,258");
  expect(screen.getByText("Fuel, Dunmarrow: litre per day")).toBeVisible();
  expect(screen.getByText("Stock ran out, need was higher")).toBeVisible();
  expect(screen.getByText(/made on 31 Dec 2025 by model 46 \(blend\).*about 8 in 10 values.*synthetic/)).toBeVisible();
  expect(await screen.findByText("91%")).toBeVisible(); // the risk of the stock that is there now
  await user.click(screen.getByText("Show the numbers as a table"));
  const text = within(screen.getByRole("table")).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
  expect(text).toEqual([
    ["2 Jan 2026", "", "7.3", "5.3 – 9"], ["1 Jan 2026", "", "2,523", "1,970 – 3,240"], ["31 Dec 2025", "900 (ran out)", "", ""], ["30 Dec 2025", "2,075", "", ""],
  ]);
});

test("the first site and supply are chosen, and each choice asks for its own forecast", async () => {
  const calls = server();
  const user = open("/forecasts?history=7", "viewer"); // 7 is not offered, so 60 is used
  await screen.findByText("Fuel, Dunmarrow: litre per day", undefined, first);
  await user.selectOptions(screen.getByLabelText("Site"), "Larkholm");
  await user.selectOptions(screen.getByLabelText("Supply"), "Water");
  await user.selectOptions(screen.getByLabelText("History"), "Last 180 days");
  expect(await screen.findByText("Water, Larkholm: litre per day")).toBeVisible();
  expect(asked(calls)).toEqual(["F1/fuel?history_days=60", "F2/fuel?history_days=60", "F2/water?history_days=60", "F2/water?history_days=180"]);
  expect(within(screen.getByLabelText("Site")).queryByText("Brackmoor")).toBeNull(); // depots have no forecast
});

test("while a new choice loads, the old chart keeps its own name and is marked as busy", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path === "/api/forecasts/F2/fuel" ? new Promise<Response>((done) => (answer = done)) : undefined));
  const user = open("/forecasts", "viewer");
  const old = await screen.findByText("Fuel, Dunmarrow: litre per day", undefined, first);
  await user.selectOptions(screen.getByLabelText("Site"), "Larkholm");
  await waitFor(() => expect(old.closest("[aria-busy=true]")).not.toBeNull());
  answer(json(forecast("F2", "fuel")));
  const now = await screen.findByText("Fuel, Larkholm: litre per day");
  expect(now.closest("[aria-busy=true]")).toBeNull();
});

test("the server's reason is shown when there is no forecast", async () => {
  server();
  open("/forecasts?site=R1&supply=fuel", "viewer");
  expect(await screen.findByRole("alert", undefined, first)).toHaveTextContent("Forecasts cover forward sites only.");
});

test("loading and an empty forecast", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path.startsWith("/api/forecasts") ? new Promise<Response>((done) => (answer = done)) : undefined));
  open("/forecasts", "viewer");
  expect(await screen.findByText("Loading the forecast…", undefined, first)).toBeVisible();
  answer(json({ ...forecast("F1", "fuel"), daily: [], totals: [] }));
  expect(await screen.findByText("There is no forecast for Fuel, Dunmarrow yet")).toBeVisible();
});
