/** The numbers and the rule behind an alert, exactly as the server stored them. */
import type { ReactNode } from "react";
import { formatDay, formatNumber, formatPercent } from "../format";

type Facts = Record<string, unknown>;
type Kind = "quantity" | "percent" | "days" | "hours" | "cm" | "tonnes" | "day" | "plain";

const KNOWN: Record<string, [label: string, kind: Kind]> = {
  probability_7_days: ["Chance of running out in 7 days", "percent"],
  planned_quantity: ["Planned quantity", "quantity"],
  quantity_for_7_days_at_95_percent: ["Needed for 7 days (95% safe)", "quantity"],
  on_hand: ["In stock", "quantity"],
  in_transit: ["On the way", "quantity"],
  days_of_supply: ["Stock lasts, at forecast use", "days"],
  forecast_7_days: ["Expected use, next 7 days", "quantity"],
  usual_per_day: ["Usual use per day", "quantity"],
  forecast_per_day: ["Expected use per day", "quantity"],
  tonnes_planned: ["Planned load", "tonnes"],
  likely_needs_not_sent: ["Likely needs not sent", "plain"],
  limits: ["Limits reached", "plain"],
  closed_at_last_report: ["Closed at the last report", "plain"],
  highest_chance_next_3_days: ["Highest closure chance, next 3 days", "percent"],
  on_day: ["On", "day"],
  expected_delay_hours_if_open: ["Expected delay if open", "hours"],
  snow_last_3_days_cm: ["Snow, last 3 days", "cm"],
  forecast_snow_next_3_days_cm: ["Forecast snow, next 3 days", "cm"],
  sites_affected: ["Sites affected", "plain"],
  weather_forecast: ["Weather forecast", "plain"],
  roads: ["Roads", "plain"],
};

type Effect = { name: string; cut_off: boolean; usual_km: number; detour_km: number | null };
const isEffect = (v: unknown): v is Effect => typeof v === "object" && v !== null && "cut_off" in v && "name" in v;

function write(value: unknown, kind: Kind, unit: string): ReactNode {
  if (value === null || value === undefined) return "Not known";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value))
    return value.length ? <ul>{value.map((item, i) => <li key={i}>{write(item, "plain", unit)}</li>)}</ul> : "None";
  if (isEffect(value))
    return value.cut_off || value.detour_km === null
      ? `${value.name}: cut off`
      : `${value.name}: ${formatNumber(value.detour_km)} km instead of ${formatNumber(value.usual_km)} km`;
  if (typeof value === "number") {
    const after = { quantity: ` ${unit}`, days: " days", hours: " hours", cm: " cm", tonnes: " t", plain: "", percent: "", day: "" };
    return kind === "percent" ? formatPercent(value) : formatNumber(value) + after[kind];
  }
  if (typeof value === "string") return kind === "day" ? formatDay(value) : value;
  return JSON.stringify(value);
}

export function Evidence({ facts }: { facts: Facts }) {
  const unit = typeof facts.unit === "string" ? facts.unit : "";
  // Known facts first, in the order above. A fact this page has never seen is still shown, under its own name.
  const names = [
    ...Object.keys(KNOWN).filter((name) => name in facts),
    ...Object.keys(facts).filter((name) => !(name in KNOWN) && name !== "unit" && name !== "rule"),
  ];
  return (
    <div className="mt-3 rounded-md bg-page p-3">
      <h3 className="text-xs font-semibold text-muted">Evidence</h3>
      <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-2 text-sm lg:grid-cols-3">
        {names.map((name) => {
          const [label, kind] = KNOWN[name] ?? [name.replaceAll("_", " "), "plain"];
          return (
            <div key={name} className={`min-w-0 ${Array.isArray(facts[name]) ? "col-span-full" : ""}`}>
              <dt className="text-muted">{label}</dt>
              <dd className="font-medium break-words">{write(facts[name], kind, unit)}</dd>
            </div>
          );
        })}
      </dl>
      {typeof facts.rule === "string" && <p className="mt-2 text-sm"><span className="text-muted">Rule:</span> {facts.rule}</p>}
    </div>
  );
}
