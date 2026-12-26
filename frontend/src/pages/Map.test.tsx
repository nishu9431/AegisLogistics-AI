import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { json, open, plan, road, server } from "../test-server";
import { place, roadState, trucksPerRoad, type Trip } from "./map-data";

const details = async () => screen.findByRole("region", { name: "Details" });
const first = { timeout: 8000 }; // the map library is loaded on first use
const line = (coordinates: [number, number][]) => ({ geometry: { coordinates } }) as Trip;

// ---------- Calculations ----------
test("right and up are not mixed up", () => expect(place([15, 60])).toEqual([60, 15]));

test("road states", () => {
  const state = (change: Parameters<typeof road>[3]) => roadState(road("A", "B", [[0, 0], [1, 1]], change));
  expect(state({ highest_chance_3_days: 0.099 })).toBe("open");
  expect(state({ highest_chance_3_days: 0.1 })).toBe("risky");
  expect(state({ highest_chance_3_days: null })).toBe("open");
  expect(state({ highest_chance_3_days: 0.01, closed_at_last_report: true })).toBe("closed");
});

test("trucks per road: out and back is one truck, and a round trip counts on every road", () => {
  const roads = [road("A", "B", [[0, 0], [1, 1], [2, 0]]), road("B", "C", [[2, 0], [3, 3]]), road("C", "A", [[3, 3], [0, 0]])];
  const outAndBack = line([[0, 0], [1, 1], [2, 0], [1, 1], [0, 0]]);
  const round = line([[0, 0], [3, 3], [2, 0], [1, 1], [0, 0]]); // driven against the drawn direction
  expect([...trucksPerRoad(roads, [outAndBack, round])]).toEqual([["A-B", 2], ["B-C", 1], ["C-A", 1]]);
});

// ---------- Page ----------
test("sites can be chosen from the list or on the map", async () => {
  server();
  const user = open("/map", "viewer");
  await user.selectOptions(await screen.findByLabelText("Site or road", undefined, first), "Dunmarrow");
  expect(await details()).toHaveTextContent(/Dunmarrow.*Critical.*Supplies at risk5.*Rations, 91% in 7 days.*Fuel, 2.8 days.*Trucks in this plan0/);
  expect(within(await details()).getByRole("link")).toHaveAttribute("href", "/alerts?site=F1");
  await user.click(screen.getByTitle("Larkholm"));
  expect(await details()).toHaveTextContent(/Larkholm.*No supply at 50% or more.*Trucks in this plan1/);
  await user.selectOptions(screen.getByLabelText("Site or road"), "Brackmoor");
  expect(await details()).toHaveTextContent("Regional depot");
  expect(screen.getByText(/Open-Meteo.com, CC BY 4.0/)).toBeVisible();
});

test("a road shows its state, its risk and what happens if it closes", async () => {
  server();
  open("/map?show=road:R1-F1", "viewer");
  expect(await screen.findByText("Dunmarrow is cut off from its depot.", undefined, first)).toBeVisible();
  expect(await details()).toHaveTextContent(/Closed, 31 Dec 2025.*42 km.*2 Jan 2026.*3.0%.*1.2 h/);
});

test("the approved plan is shown first, and another or none can be chosen", async () => {
  const calls = server(undefined, { plans: [plan({ id: 41 }), plan({ id: 38, status: "approved" })] });
  const user = open("/map", "viewer");
  const pick = await screen.findByLabelText("Delivery plan", undefined, first);
  expect(pick).toHaveDisplayValue("Balanced (38, approved)");
  const bands = () => document.querySelectorAll('path[stroke="#9cc4f2"]').length;
  expect(bands()).toBe(1);
  await user.selectOptions(pick, "Do not show a plan");
  await waitFor(() => expect(bands()).toBe(0));
  await user.selectOptions(pick, "Balanced (41, proposed)");
  await waitFor(() => expect(bands()).toBe(1));
  expect(calls.filter((c) => c.path === "/api/map").length).toBe(2); // one request per plan
});

test("without any plan the map still works", async () => {
  server(undefined, { plans: [] });
  open("/map", "viewer");
  expect(await screen.findByLabelText("Delivery plan", undefined, first)).toHaveDisplayValue("Do not show a plan");
  expect(screen.getByTitle("Dunmarrow")).toBeInTheDocument();
});

test("loading and error", async () => {
  let answer!: (r: Response) => void;
  server((path) => (path === "/api/map" ? new Promise<Response>((done) => (answer = done)) : undefined));
  open("/map", "viewer");
  expect(await screen.findByText("Loading the map…", undefined, first)).toBeVisible();
  answer(json({ detail: "No such plan." }, 404));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Could not load the map");
  expect(alert).toHaveTextContent("No such plan.");
});

test("a site name is shown as text and never runs as code", async () => {
  server((path) => (path === "/api/map" ? json({ coordinates: "", data: "", trips: [], roads: { type: "FeatureCollection", features: [] }, sites: { type: "FeatureCollection", features: [
    ["X", "<img src=x onerror=alert(1)>", [0, 0]], ["Y", "Other", [9, 9]]].map(([code, name, coordinates]) => ({ type: "Feature", geometry: { type: "Point", coordinates },
      properties: { code, name, kind: "regional", elevation_m: 1, level: null } })) } }) : undefined));
  open("/map", "viewer");
  await screen.findByLabelText("Site or road", undefined, first);
  expect(document.querySelector(".leaflet-container img")).toBeNull();
});
