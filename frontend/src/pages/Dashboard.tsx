import type { ReactNode } from "react";
import { Link } from "react-router";
import { useInventory, useSummary, type Stock } from "../api/queries";
import { Empty, Loaded } from "../components/Loaded";
import { Severity } from "../components/Severity";
import { formatDay, formatNumber, formatPercent } from "../format";

const SHOWN = 8;

function Tile({ label, value, children }: { label: string; value: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-line bg-card p-4">
      <dt className="text-sm text-muted">{label}</dt>
      <dd>
        <span className="block text-3xl font-semibold">{value}</span>
        <span className="mt-1 block text-sm text-muted">{children}</span>
      </dd>
    </div>
  );
}

function Numbers() {
  return (
    <Loaded query={useSummary()} what="the main numbers">
      {(s) => (
        <>
          <dl className="grid grid-cols-2 gap-3 md:gap-4 xl:grid-cols-3">
            {s.supplies > 0 ? (
              <Tile label="Supplies at risk" value={formatNumber(s.supplies_at_risk)}>
                of {s.supplies} may run out within 7 days; {s.supplies_critical} critical
              </Tile>
            ) : (
              <Tile label="Supplies at risk" value="–">Not calculated yet</Tile>
            )}
            <Tile label="Sites at risk" value={s.supplies > 0 ? formatNumber(s.sites_at_risk) : "–"}>
              with at least one supply at risk
            </Tile>
            <Tile label="Open alerts" value={formatNumber(s.open_recommendations)}>
              <Link to="/alerts" className="font-medium text-brand underline">See alerts</Link>
            </Tile>
            <Tile label="Roads closed" value={formatNumber(s.roads_closed)}>at the last report</Tile>
            <Tile label="Shipments on the way" value={formatNumber(s.shipments_in_transit)}>sent, not yet arrived</Tile>
            <Tile
              label="Time without stock"
              value={s.stockout_share_last_30_days === null ? "–" : formatPercent(s.stockout_share_last_30_days, 1)}
            >
              average over all supplies at forward sites, last 30 days
            </Tile>
          </dl>
          <section aria-labelledby="plan" className="mt-4 rounded-lg border border-line bg-card p-4">
            <h2 id="plan" className="font-semibold">Delivery plan</h2>
            <p className="mt-1 text-sm">
              {s.plan_day === null ? "No plan has been calculated yet."
                : s.plan_approved ? `A plan for ${formatDay(s.plan_day)} is approved.`
                : `No plan for ${formatDay(s.plan_day)} is approved yet. A planner must choose one.`}{" "}
              <Link to="/plans" className="font-medium text-brand underline">See plans</Link>
            </p>
          </section>
        </>
      )}
    </Loaded>
  );
}

function Chance({ value, level }: { value: number; level: Stock["level"] }) {
  const fill = level === "critical" ? "bg-critical" : "bg-warning";
  return (
    <span className="flex items-center gap-2">
      <span className="w-11 text-right tabular-nums">{formatPercent(value)}</span>
      <span aria-hidden="true" className="h-2 w-24 overflow-hidden rounded-full bg-line max-sm:hidden">
        <span className={`block h-full rounded-full ${fill}`} style={{ width: `${value * 100}%` }} />
      </span>
    </span>
  );
}

const cell = "px-3 py-2 text-left";

function Shortages() {
  return (
    <section aria-labelledby="urgent" className="mt-8">
      <h2 id="urgent" className="text-lg font-semibold">Most urgent shortages</h2>
      <p className="mb-3 text-sm text-muted">Chance of running out within 7 days if nothing more is sent. “Lasts” uses the average use of the last 30 days.</p>
      <Loaded query={useInventory()} what="the shortages">
        {(stock) => {
          // The server already sorts by urgency.
          const known = stock.filter((row) => row.chance_7_days !== null);
          const risky = known.filter((row) => row.level === "critical" || row.level === "warning");
          if (!known.length) return <Empty title="Shortage risk has not been calculated yet" />;
          if (!risky.length) return <Empty title="No supply is at risk">None has a 50% or higher chance of running out within 7 days.</Empty>;
          return (
            <>
              <div className="overflow-x-auto rounded-lg border border-line bg-card">
                <table className="w-full text-sm">
                  <thead className="border-b border-line text-muted">
                    <tr>
                      <th className={cell}>Site</th>
                      <th className={cell}>Supply</th>
                      <th className={`${cell} text-right max-md:hidden`}>In stock</th>
                      <th className={`${cell} text-right`}>Lasts</th>
                      <th className={cell}>Chance</th>
                      <th className={`${cell} max-sm:hidden`}>Level</th>
                    </tr>
                  </thead>
                  <tbody>
                    {risky.slice(0, SHOWN).map((row) => (
                      <tr key={row.site + row.category} className="border-b border-line last:border-0">
                        <td className={cell}>
                          <Link to={`/alerts?site=${row.site}`} className="text-brand hover:underline">{row.site_name}</Link>
                        </td>
                        <td className={cell}>{row.category_name}</td>
                        <td className={`${cell} text-right tabular-nums max-md:hidden`}>{formatNumber(row.on_hand)} {row.unit}</td>
                        <td className={`${cell} text-right whitespace-nowrap tabular-nums`}>
                          {row.days_of_supply === null ? "–" : `${formatNumber(row.days_of_supply)} days`}
                        </td>
                        <td className={cell}><Chance value={row.chance_7_days!} level={row.level} /></td>
                        <td className={`${cell} max-sm:hidden`}><Severity level={row.level === "critical" ? "critical" : "warning"} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-sm text-muted">
                Showing {Math.min(SHOWN, risky.length)} of {risky.length}.{" "}
                <Link to="/alerts?kind=shortage" className="text-brand underline">See all shortage alerts</Link>
              </p>
            </>
          );
        }}
      </Loaded>
    </section>
  );
}

export function Dashboard() {
  return (
    <div className="max-w-6xl">
      <h1 className="mb-6 text-2xl font-semibold">Dashboard</h1>
      <Numbers />
      <Shortages />
    </div>
  );
}
