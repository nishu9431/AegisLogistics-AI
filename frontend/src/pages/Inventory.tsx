import type { ReactNode } from "react";
import { Link } from "react-router";
import { useInventory, type Stock } from "../api/queries";
import { Empty, Loaded } from "../components/Loaded";
import { Pick } from "../components/Pick";
import { Severity } from "../components/Severity";
import { useFilters } from "../components/filters";
import { formatDay, formatNumber, formatPercent } from "../format";

type Options = [string, string][];
const LEVELS: Options = [["critical", "Critical (80% or more)"], ["warning", "Warning (50–80%)"], ["ok", "Below 50%"], ["none", "Not calculated (depots)"]];
const ORDERS: Record<string, { name: string; compare?: (a: Stock, b: Stock) => number }> = {
  "": { name: "Most urgent first" }, // the server's own order
  days: { name: "Shortest supply first", compare: (a, b) => (a.days_of_supply ?? Infinity) - (b.days_of_supply ?? Infinity) },
  site: { name: "Site name", compare: (a, b) => a.site_name.localeCompare(b.site_name) },
  supply: { name: "Supply name", compare: (a, b) => a.category_name.localeCompare(b.category_name) },
};
const options = (rows: Stock[], code: "site" | "category", name: "site_name" | "category_name"): Options =>
  [...new Map(rows.map((r) => [r[code], r[name]]))].sort((a, b) => a[1].localeCompare(b[1]));

const right = "px-2 py-2 text-right whitespace-nowrap tabular-nums";
const head = "px-2 py-2 text-right align-bottom";
const known = (value: number | null, write: (value: number) => string): ReactNode =>
  value === null ? <span className="text-muted">–</span> : write(value);

function Row({ row }: { row: Stock }) {
  const full = row.capacity > 0 ? row.on_hand / row.capacity : null;
  return (
    <tr className="border-b border-line last:border-0">
      <th scope="row" className="sticky left-0 bg-card px-3 py-2 text-left font-normal">
        <span className="block font-medium">{row.site_name}</span>{" "}
        <span className="text-muted">{row.category_name}</span>
      </th>
      <td className={right}>
        {formatNumber(row.on_hand)} {row.unit}
        {full !== null && <span className="block text-xs text-muted">{formatPercent(full)} of capacity</span>}
        {row.in_transit > 0 && <span className="block text-xs text-muted">+{formatNumber(row.in_transit)} on the way</span>}
      </td>
      <td className={right}>{known(row.average_daily_use, formatNumber)}</td>
      <td className={right}>{known(row.days_of_supply, (v) => `${formatNumber(v)} days`)}</td>
      <td className={right}>{known(row.chance_7_days, formatPercent)}</td>
      <td className={right}>{known(row.chance_15_days, formatPercent)}</td>
      <td className={right}>{known(row.chance_30_days, formatPercent)}</td>
      <td className="px-3 py-2">
        {row.level === null ? <span className="text-muted">–</span> : row.level === "ok"
          ? <span className="inline-flex items-center gap-1.5 whitespace-nowrap"><span aria-hidden="true" className="text-ok">●</span>Below 50%</span>
          : <Severity level={row.level} />}
      </td>
      <td className={right}>{known(row.reorder_7_days, formatNumber)}</td>
      <td className="px-3 py-2">
        {row.site_kind === "forward" && (
          <Link to={`/forecasts?site=${row.site}&supply=${row.category}`} className="text-brand underline" aria-label={`Forecast for ${row.category_name}, ${row.site_name}`}>
            Forecast
          </Link>
        )}
      </td>
    </tr>
  );
}

export function Inventory() {
  const { get, change, clear } = useFilters();
  const [site, supply, level] = [get("site"), get("supply"), get("level")];
  const order = ORDERS[get("sort")] ?? ORDERS[""]!;

  return (
    <div className="max-w-7xl">
      <h1 className="text-2xl font-semibold">Inventory</h1>
      <p className="mt-1 text-muted">Stock at every site, with the chance that it runs out if nothing more is sent.</p>
      <div className="mt-5">
        <Loaded query={useInventory()} what="the stock">
          {(all) => {
            if (!all.length) return <Empty title="There is no stock data yet" />;
            const rows = all.filter((r) => (!site || r.site === site) && (!supply || r.category === supply) && (!level || (r.level ?? "none") === level));
            const sorted = order.compare ? [...rows].sort(order.compare) : rows;
            const filtered = Boolean(site || supply || level);
            const reset = <button type="button" className="font-medium text-brand underline" onClick={clear}>Clear filters</button>;
            return (
              <>
                <fieldset className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                  <legend className="sr-only">Filters</legend>
                  <Pick label="Site" value={site} all="All sites" options={options(all, "site", "site_name")} onChange={(v) => change("site", v)} />
                  <Pick label="Supply" value={supply} all="All supplies" options={options(all, "category", "category_name")} onChange={(v) => change("supply", v)} />
                  <Pick label="Risk in 7 days" value={level} all="All levels" options={LEVELS} onChange={(v) => change("level", v)} />
                  <Pick label="Order" value={get("sort") in ORDERS ? get("sort") : ""} options={Object.entries(ORDERS).map(([code, o]) => [code, o.name])} onChange={(v) => change("sort", v)} />
                </fieldset>
                <p className="mt-5 mb-3 text-sm text-muted">
                  {filtered ? `${rows.length} of ${all.length}` : all.length} stocks, counted on {formatDay(all[0]!.as_of)}{filtered && <> · {reset}</>}
                </p>
                {!rows.length ? <Empty title="No stock matches these filters">{reset}</Empty> : (
                  <div role="region" aria-label="Stock table" tabIndex={0} className="relative overflow-x-auto rounded-lg border border-line bg-card">
                    <table className="w-full text-sm">
                      <thead className="border-b border-line text-muted">
                        <tr>
                          <th rowSpan={2} className="sticky left-0 bg-card px-3 py-2 text-left align-bottom">Site and supply</th>
                          <th rowSpan={2} className={head}>In stock</th>
                          <th rowSpan={2} className={head}>Use per day</th>
                          <th rowSpan={2} className={head}>Lasts</th>
                          <th colSpan={3} scope="colgroup" className="px-3 pt-2 text-center">Chance of running out in</th>
                          <th rowSpan={2} className="px-3 py-2 text-left align-bottom">Risk in 7 days</th>
                          <th rowSpan={2} className={head}>Suggested order</th>
                          <th rowSpan={2} className="px-3 py-2"><span className="sr-only">Forecast</span></th>
                        </tr>
                        <tr>{[7, 15, 30].map((n) => <th key={n} className={right}>{n} days</th>)}</tr>
                      </thead>
                      <tbody>{sorted.map((row) => <Row key={row.site + row.category} row={row} />)}</tbody>
                    </table>
                  </div>
                )}
                <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted">
                  <li>“Use per day” is the average of the last 30 days, without days when the stock ran out.</li>
                  <li>“Suggested order” covers 7 days plus the delivery time, with 95% safety. It is limited by the storage space.</li>
                  <li>The risk is only calculated for forward sites, not for depots.</li>
                </ul>
              </>
            );
          }}
        </Loaded>
      </div>
    </div>
  );
}
