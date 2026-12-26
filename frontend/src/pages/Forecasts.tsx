import type { ReactNode } from "react";
import { Link } from "react-router";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useForecast, useInventory, useMeta, type Forecast } from "../api/queries";
import { Empty, Loaded } from "../components/Loaded";
import { Pick } from "../components/Pick";
import { useFilters } from "../components/filters";
import { formatDay, formatNumber, formatPercent, formatShortDay } from "../format";
import { chartDays, type ChartDay } from "./forecast-data";

const HISTORY = ["30", "60", "90", "180"];
const [ACTUAL, FORECAST, SHORT] = ["var(--color-actual)", "var(--color-forecast)", "var(--color-critical)"];
const round = (value: number) => formatNumber(value, value < 20 ? 1 : 0);

function Key({ children, text }: { children: ReactNode; text: string }) {
  return <li className="flex items-center gap-2"><svg aria-hidden="true" width="24" height="12">{children}</svg>{text}</li>;
}

function Hint({ active, payload, unit }: { active?: boolean; payload?: readonly { payload: ChartDay }[]; unit: string }) {
  const d = payload?.[0]?.payload;
  if (!active || !d) return null;
  return (
    <div className="rounded-md border border-line bg-card p-3 text-sm shadow-sm">
      <p className="text-muted">{formatDay(d.day)}</p>
      {d.used !== undefined && <p><strong>{round(d.used)} {unit}</strong> used</p>}
      {d.short !== undefined && <p>Stock ran out: the need was higher</p>}
      {d.middle !== undefined && <p><strong>{round(d.middle)} {unit}</strong> expected</p>}
      {d.range && <p>Likely {round(d.range[0])} to {round(d.range[1])}</p>}
    </div>
  );
}

function Chart({ data, name }: { data: Forecast; name: string }) {
  const days = chartDays(data);
  const ranOut = data.history.some((d) => d.stockout);
  return (
    <figure className="rounded-lg border border-line bg-card p-4">
      <figcaption className="font-medium">{name}: {data.unit} per day</figcaption>
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
        <Key text="Used"><line x1="0" x2="24" y1="6" y2="6" stroke={ACTUAL} strokeWidth="2" /></Key>
        {ranOut && <Key text="Stock ran out, need was higher"><circle cx="12" cy="6" r="4" fill="white" stroke={SHORT} strokeWidth="2" /></Key>}
        <Key text="Expected"><line x1="0" x2="24" y1="6" y2="6" stroke={FORECAST} strokeWidth="2" strokeDasharray="6 3" /></Key>
        <Key text="Likely range (80%)"><rect width="24" height="12" fill={FORECAST} opacity="0.2" /></Key>
      </ul>
      <div className="mt-3 h-72 md:h-96">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={days} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} title={`Use and forecast of ${name}. The same numbers are in the table below.`}>
            <CartesianGrid vertical={false} stroke="var(--color-line)" />
            <XAxis dataKey="day" tickFormatter={formatShortDay} minTickGap={40} tickLine={false} axisLine={{ stroke: "var(--color-line)" }} tick={{ fill: "var(--color-muted)", fontSize: 12 }} />
            <YAxis width={52} domain={[0, "auto"]} tickFormatter={(v: number) => formatNumber(v)} tickLine={false} axisLine={false} tick={{ fill: "var(--color-muted)", fontSize: 12 }} />
            <Tooltip content={<Hint unit={data.unit} />} cursor={{ stroke: "var(--color-muted)" }} isAnimationActive={false} />
            {data.daily[0] && <ReferenceLine x={data.daily[0].day} stroke="var(--color-muted)" strokeDasharray="2 3" />}
            <Area dataKey="range" stroke="none" fill={FORECAST} fillOpacity={0.2} activeDot={false} isAnimationActive={false} />
            <Line dataKey="used" stroke={ACTUAL} strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line dataKey="middle" stroke={FORECAST} strokeWidth={2} strokeDasharray="6 3" dot={false} isAnimationActive={false} />
            <Line dataKey="short" stroke="none" dot={{ r: 4, fill: "white", stroke: SHORT, strokeWidth: 2, strokeDasharray: "" }} activeDot={false} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function Numbers({ data }: { data: Forecast }) {
  const cell = "px-3 py-1 text-right tabular-nums";
  return (
    <details className="mt-4 rounded-lg border border-line bg-card">
      <summary className="cursor-pointer px-4 py-3 text-sm font-medium">Show the numbers as a table</summary>
      <div tabIndex={0} role="region" aria-label="Numbers of the chart" className="max-h-96 overflow-auto border-t border-line">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-card text-muted">
            <tr><th className="px-3 py-2 text-left">Day</th><th className={cell}>Used</th><th className={cell}>Expected</th><th className={cell}>Likely range</th></tr>
          </thead>
          <tbody>
            {chartDays(data).reverse().map((d) => (
              <tr key={d.day}>
                <th scope="row" className="px-3 py-1 text-left font-normal">{formatDay(d.day)}</th>
                <td className={cell}>{d.used !== undefined && round(d.used)}{d.short !== undefined && " (ran out)"}</td>
                <td className={cell}>{d.middle !== undefined && round(d.middle)}</td>
                <td className={cell}>{d.range && `${round(d.range[0])} – ${round(d.range[1])}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** What the forecast means for the stock that is there now. */
function StockNow({ site, category }: { site: string; category: string }) {
  const stock = useInventory().data?.find((r) => r.site === site && r.category === category);
  if (!stock) return null;
  return (
    <p className="mt-4 text-sm">
      In stock now: <strong>{formatNumber(stock.on_hand)} {stock.unit}</strong>
      {stock.in_transit > 0 && <>, and {formatNumber(stock.in_transit)} on the way</>}.
      {stock.chance_7_days !== null && <> Chance of running out within 7 days if nothing more is sent: <strong>{formatPercent(stock.chance_7_days)}</strong>.</>}{" "}
      <Link to={`/inventory?site=${site}`} className="font-medium text-brand underline">See the stock of this site</Link>
    </p>
  );
}

function Result({ site, category, historyDays }: { site: string; category: string; historyDays: number }) {
  const query = useForecast(site, category, historyDays);
  const meta = useMeta();
  return (
    <Loaded query={query} what="the forecast">
      {(f) => {
        // Names come from the reply, so while a new choice loads, the old chart keeps its own name.
        const name = `${meta.data?.categories.find((c) => c.code === f.category)?.name ?? f.category}, ${meta.data?.sites.find((s) => s.code === f.site)?.name ?? f.site}`;
        if (!f.daily.length) return <Empty title={`There is no forecast for ${name} yet`} />;
        return (
          <div aria-busy={query.isPlaceholderData} className={query.isPlaceholderData ? "opacity-50" : ""}>
            <h2 className="text-lg font-semibold">Expected need</h2>
            <dl className="mt-2 mb-4 grid gap-3 sm:grid-cols-3">
              {f.totals.map((t) => (
                <div key={t.days} className="rounded-lg border border-line bg-card p-4">
                  <dt className="text-sm text-muted">Next {t.days} days</dt>
                  <dd>
                    <span className="block text-2xl font-semibold">{round(t.middle)} {f.unit}</span>
                    <span className="text-sm text-muted">likely {round(t.low)} to {round(t.high)}</span>
                  </dd>
                </div>
              ))}
            </dl>
            <Chart data={f} name={name} />
            <StockNow site={f.site} category={f.category} />
            <Numbers data={f} />
            <p className="mt-4 text-sm text-muted">
              Forecast made on {formatDay(f.made_on)} by model {f.model_id} ({f.algorithm.replaceAll("_", " ")}). {f.range_meaning}. All use data is synthetic.
            </p>
          </div>
        );
      }}
    </Loaded>
  );
}

export default function Forecasts() {
  const { get, change } = useFilters(); // ?site=F1&supply=fuel&history=60
  const history = HISTORY.includes(get("history")) ? get("history") : "60";
  return (
    <div className="max-w-6xl">
      <h1 className="text-2xl font-semibold">Forecasting</h1>
      <p className="mt-1 text-muted">Recent use and expected need for the next 30 days, at forward sites.</p>
      <div className="mt-5">
        <Loaded query={useMeta()} what="the sites and supplies">
          {({ sites, categories }) => {
            const forward = sites.filter((s) => s.kind === "forward");
            const site = get("site") || forward[0]?.code;
            const supply = get("supply") || categories[0]?.code;
            if (!site || !supply) return <Empty title="There are no forward sites or supplies yet" />;
            return (
              <>
                <fieldset className="mb-6 grid max-w-3xl grid-cols-2 gap-3 sm:grid-cols-3">
                  <legend className="sr-only">Choose a forecast</legend>
                  <Pick label="Site" value={site} options={forward.map((s) => [s.code, s.name])} onChange={(v) => change("site", v)} />
                  <Pick label="Supply" value={supply} options={categories.map((c) => [c.code, c.name])} onChange={(v) => change("supply", v)} />
                  <Pick label="History" value={history} options={HISTORY.map((n) => [n, `Last ${n} days`])} onChange={(v) => change("history", v)} />
                </fieldset>
                <Result site={site} category={supply} historyDays={Number(history)} />
              </>
            );
          }}
        </Loaded>
      </div>
    </div>
  );
}
