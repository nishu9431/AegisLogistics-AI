/** A pretend API for the tests. It follows the same rules as the real one, which ../tests/test_api.py checks. */
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { App, newCache } from "./App";
import { setToken, type Role } from "./api/client";
import type { Advice, Forecast, Job, MapLayers, Plan, PlanDetail, Stock } from "./api/queries";
import type { components } from "./api/schema";

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

export const summary: components["schemas"]["Summary"] = {
  as_of: "2025-12-31", supplies: 64, supplies_at_risk: 13, supplies_critical: 9, sites_at_risk: 5, roads_closed: 2,
  shipments_in_transit: 17, open_recommendations: 3, plan_day: "2026-01-01", plan_approved: false, stockout_share_last_30_days: 0.0345,
};

export const stock = (change: Partial<Stock> = {}): Stock => ({
  site: "F1", site_name: "Dunmarrow", site_kind: "forward", category: "fuel", category_name: "Fuel", unit: "litre", as_of: "2025-12-31",
  on_hand: 1234.5, in_transit: 0, capacity: 9000, average_daily_use: 400, days_of_supply: 3.1, chance_7_days: 0.91, chance_15_days: 1,
  chance_30_days: 1, reorder_7_days: 3000, level: "critical", data_kind: "synthetic", ...change,
});

export const advice = (change: Partial<Advice> = {}): Advice => ({
  id: 1, kind: "shortage", severity: "critical", message: "Dunmarrow: fuel has a 91% chance of running out.",
  evidence: { rule: "probability of 50% or more", unit: "litre", on_hand: 1234.5, days_of_supply: 3.1, probability_7_days: 0.91 },
  site: "F1", category: "fuel", road: null, plan_id: null, model_id: 7, model: "forecast error distribution", status: "open",
  created_at: "2026-01-01T06:00:00Z", decided_by: null, decided_at: null, ...change,
});

export const plan = (change: Partial<Plan> = {}): Plan => ({
  id: 38, plan_day: "2026-01-01", strategy: "balanced", status: "proposed", cost: 9225.69, trips: 2, tonnes: 6, expected_lost_supply_days: 1.71,
  unmet_supplies: 0, limits: ["Brackmoor: every light truck is in use"], decided_by: null, decided_at: null, ...change,
});
export const plans = () => [
  plan({ id: 37, strategy: "lowest_cost", cost: 7362.68, expected_lost_supply_days: 2.34, unmet_supplies: 1 }),
  plan(),
  plan({ id: 39, strategy: "lowest_risk", cost: 10681.39, expected_lost_supply_days: 1.57 }),
];
const detail = (p: Plan): PlanDetail => ({
  ...p,
  trips_detail: [
    { id: 1, vehicle: "Light truck", load_kg: 1500, capacity_kg: 2000, km: 84, route: ["R1", "F2", "R1"],
      deliveries: [{ site: "F2", site_name: "Larkholm", category: "water", quantity: 1500, unit: "litre" }] },
    { id: 2, vehicle: "Heavy truck", load_kg: 4500, capacity_kg: 5000, km: 130.5, route: ["R1", "F1", "F2", "R1"],
      deliveries: [{ site: "F1", site_name: "Dunmarrow", category: "fuel", quantity: 2500, unit: "litre" }, { site: "F2", site_name: "Larkholm", category: "water", quantity: 2000, unit: "litre" }] },
  ],
  unmet: p.unmet_supplies ? [{ site: "F1", site_name: "Dunmarrow", category: "fuel", quantity: 120, unit: "litre" }] : [],
});

type Road = MapLayers["roads"]["features"][number];
export const road = (from: string, to: string, line: [number, number][], change: Partial<Road["properties"]> = {}): Road => ({
  type: "Feature", geometry: { type: "LineString", coordinates: line },
  properties: { from, to, name: `${from}-${to}`, distance_km: 42, max_elevation_m: 2100, steepest_pct: 7.5, closed_at_last_report: false, last_report: "2025-12-31",
    risk: [{ day: "2026-01-02", closure_chance: 0.0302, delay_hours_if_open: 1.2 }], highest_chance_3_days: 0.03, if_closed: "No site needs a longer route.", ...change },
});
const site = (code: string, name: string, at: [number, number], level: "critical" | "ok" | null) => ({
  type: "Feature" as const, geometry: { type: "Point" as const, coordinates: at },
  properties: { code, name, kind: level ? ("forward" as const) : ("regional" as const), elevation_m: 1500, level, forecast: null,
    lowest_days_of_supply: level && 2.8, lowest_supply: level && "Fuel", shortage_chance_7_days: level && 0.91, shortage_supply: level && "Rations", supplies_at_risk: level && 5 },
});
const map = (chosen: Plan[]): MapLayers => ({
  coordinates: "km", data: "Synthetic network. Weather: Open-Meteo.com, CC BY 4.0.",
  sites: { type: "FeatureCollection", features: [site("R1", "Brackmoor", [65, 90], null), site("F1", "Dunmarrow", [100, 115], "critical"), site("F2", "Larkholm", [95, 90], "ok")] },
  roads: { type: "FeatureCollection", features: [
    road("R1", "F2", [[65, 90], [80, 93.6], [95, 90]], { name: "Brackmoor-Larkholm", highest_chance_3_days: 0.25 }),
    road("R1", "F1", [[65, 90], [85, 105], [100, 115]], { name: "Brackmoor-Dunmarrow", closed_at_last_report: true, if_closed: "Dunmarrow is cut off from its depot." }),
  ] },
  trips: chosen.map((p) => ({ plan_id: p.id, plan_day: p.plan_day, strategy: p.strategy, status: p.status, type: "FeatureCollection", features: [
    { type: "Feature", geometry: { type: "LineString", coordinates: [[65, 90], [80, 93.6], [95, 90], [80, 93.6], [65, 90]] },
      properties: { trip: 1, vehicle: "Light truck", load_kg: 1500, capacity_kg: 2000, km: 84, stops: ["Larkholm"], highest_chance_next_day: 0.01 } }] })),
});

export const forecast = (site: string, category: string): Forecast => ({
  site, category, unit: "litre", made_on: "2025-12-31", model_id: 46, algorithm: "blend", range_meaning: "80% range: about 8 in 10 values",
  history: [
    { day: "2025-12-30", issued: 2075, closing: 900, received: 0, stockout: false },
    { day: "2025-12-31", issued: 900, closing: 0, received: 0, stockout: true },
  ],
  daily: [{ day: "2026-01-01", low: 1969.86, middle: 2523.24, high: 3239.88 }, { day: "2026-01-02", low: 5.25, middle: 7.31, high: 9 }],
  totals: [{ days: 7, low: 14537.87, middle: 17500.68, high: 21257.6 }, { days: 15, low: 32882, middle: 38112, high: 45964 }, { days: 30, low: 65599, middle: 74801, high: 89265 }],
});

export const job = (change: Partial<Job> = {}): Job => ({
  kind: "plan", status: "running", started_by: "planner@example.com", started_at: "2026-01-01T08:00:00Z", finished_at: null, message: "Working...", ...change,
});

const meta = {
  notice: "Synthetic test notice.", as_of: "2025-12-31", sources: [],
  sites: [{ code: "R1", name: "Brackmoor", kind: "regional", elevation_m: 1500 }, { code: "F1", name: "Dunmarrow", kind: "forward", elevation_m: 900 }, { code: "F2", name: "Larkholm", kind: "forward", elevation_m: 1200 }],
  categories: [{ code: "fuel", name: "Fuel", unit: "litre", kg_per_unit: 0.8 }, { code: "water", name: "Water", unit: "litre", kg_per_unit: 1 }],
};

type Special = (path: string, request: Request) => Response | Promise<Response> | undefined;
type Data = { summary?: unknown; stock?: Stock[]; advice?: Advice[]; plans?: Plan[] };

/** Each person's token is "token-<role>" and their email is "<role>@example.com". `special` can replace any answer. */
export function server(special: Special = () => undefined, data: Data = {}) {
  const calls: { path: string; query: string; method: string; token: string | null; body: string }[] = [];
  let alerts = data.advice ?? [advice()];
  let proposals = data.plans ?? plans();
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    const path = url.pathname;
    const token = request.headers.get("Authorization");
    const body = await request.clone().text();
    calls.push({ path, query: url.search, method: request.method, token, body });
    const answer = special(path, request);
    if (answer) return answer;
    const account = (role: string) => ({ id: 1, email: `${role}@example.com`, role, is_active: true });
    if (path === "/api/auth/login") {
      const form = new URLSearchParams(body);
      if (form.get("password") !== "right & proper+1") return json({ detail: "Wrong email or password." }, 401);
      const role = form.get("username")!.split("@")[0]!;
      return json({ access_token: `token-${role}`, token_type: "bearer", expires_in: 28800, user: account(role) });
    }
    if (!token) return json({ detail: "Not authenticated" }, 401);
    const role = token.replace("Bearer token-", "");
    if (path === "/api/auth/me") return json(account(role));
    if (path === "/api/meta") return json(meta);
    if (path === "/api/summary") return json(data.summary ?? summary);
    if (path === "/api/inventory") return json(data.stock ?? [stock()]);
    const wanted = path.match(/^\/api\/forecasts\/(\w+)\/(\w+)$/);
    if (wanted) return /^F\d$/.test(wanted[1]!) ? json(forecast(wanted[1]!, wanted[2]!)) : json({ detail: "There is no forecast for this supply. Forecasts cover forward sites only." }, 404);
    if (path === "/api/recommendations") return json(alerts.filter((a) => a.status === (url.searchParams.get("status") ?? "open")));
    if (path === "/api/jobs/latest") return json(null);
    if (path === "/api/jobs/plan") return role === "planner" ? json(job(), 202) : json({ detail: "Only a planner can do this." }, 403);
    if (path === "/api/plans") return json(proposals);
    if (path === "/api/map") {
      const id = url.searchParams.get("plan_id");
      return json(map(proposals.filter((p) => id === null || String(p.id) === id)));
    }
    const one = path.match(/^\/api\/plans\/(\d+)(\/decision)?$/);
    if (one) {
      const found = proposals.find((p) => p.id === Number(one[1]));
      if (!found) return json({ detail: "No such plan." }, 404);
      if (!one[2]) return json(detail(found));
      if (role !== "planner") return json({ detail: "Only a planner can do this." }, 403);
      const saved: Plan = { ...found, status: JSON.parse(body).decision, decided_by: `${role}@example.com`, decided_at: "2026-01-01T08:00:00Z" };
      proposals = proposals.map((p) => (p.id === saved.id ? saved : p));
      return json(saved);
    }
    const decision = path.match(/^\/api\/recommendations\/(\d+)\/decision$/);
    if (decision && request.method === "POST") {
      if (role !== "planner") return json({ detail: "Only a planner can do this." }, 403);
      const old = alerts.find((a) => a.id === Number(decision[1]));
      if (!old) return json({ detail: "No such recommendation." }, 404);
      if (old.status !== "open") return json({ detail: `This recommendation is already ${old.status}.` }, 409);
      const saved: Advice = { ...old, status: JSON.parse(body).decision, decided_by: `${role}@example.com`, decided_at: "2026-01-01T08:00:00Z" };
      alerts = alerts.map((a) => (a.id === saved.id ? saved : a));
      return json(saved);
    }
    return json({ detail: "Not Found" }, 404);
  });
  return calls;
}

export function open(path = "/", role?: Role) {
  if (role) setToken(`token-${role}`);
  render(<MemoryRouter initialEntries={[path]}><App cache={newCache()} /></MemoryRouter>);
  return userEvent.setup();
}
