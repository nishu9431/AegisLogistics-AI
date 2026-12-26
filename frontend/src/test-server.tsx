/** A pretend API for the tests. It follows the same rules as the real one, which ../tests/test_api.py checks. */
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { App, newCache } from "./App";
import { setToken, type Role } from "./api/client";
import type { Advice, Stock } from "./api/queries";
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

const meta = {
  notice: "Synthetic test notice.", as_of: "2025-12-31", sources: [],
  sites: [{ code: "F1", name: "Dunmarrow", kind: "forward", elevation_m: 900 }, { code: "F2", name: "Larkholm", kind: "forward", elevation_m: 1200 }],
  categories: [{ code: "fuel", name: "Fuel", unit: "litre", kg_per_unit: 0.8 }, { code: "water", name: "Water", unit: "litre", kg_per_unit: 1 }],
};

type Special = (path: string, request: Request) => Response | Promise<Response> | undefined;
type Data = { summary?: unknown; stock?: Stock[]; advice?: Advice[] };

/** Each person's token is "token-<role>" and their email is "<role>@example.com". `special` can replace any answer. */
export function server(special: Special = () => undefined, data: Data = {}) {
  const calls: { path: string; method: string; token: string | null; body: string }[] = [];
  let alerts = data.advice ?? [advice()];
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    const path = url.pathname;
    const token = request.headers.get("Authorization");
    const body = await request.clone().text();
    calls.push({ path, method: request.method, token, body });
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
    if (path === "/api/recommendations") return json(alerts.filter((a) => a.status === (url.searchParams.get("status") ?? "open")));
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
