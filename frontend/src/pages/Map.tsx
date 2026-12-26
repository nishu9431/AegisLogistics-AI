import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Fragment, useEffect, useMemo, type ReactNode } from "react";
import { MapContainer, Marker, Polyline, useMap as useLeaflet } from "react-leaflet";
import { Link, useSearchParams } from "react-router";
import { STRATEGY, firstPlan, useMap, usePlans, type MapLayers } from "../api/queries";
import { Loaded } from "../components/Loaded";
import { Pick } from "../components/Pick";
import { Severity } from "../components/Severity";
import { formatDay, formatNumber, formatPercent } from "../format";
import { RISKY, place, roadId, roadState, trucksPerRoad, type Road, type RoadState, type Site } from "./map-data";

const ROAD_LOOK: Record<RoadState, { color: string; weight: number; dashArray?: string }> = {
  open: { color: "#7a7f87", weight: 2 },
  risky: { color: "#d9581a", weight: 4 },
  closed: { color: "#a32426", weight: 4, dashArray: "6 8" },
};
const TRIP_COLOUR = "#9cc4f2";
const LEVEL_LOOK = {
  critical: ["◆", "text-critical", "Critical: 80% or more"],
  warning: ["▲", "text-warning", "Warning: 50–80%"],
  ok: ["●", "text-ok", "Below 50%"],
  depot: ["■", "text-ink", "Depot"],
} as const;

/** The sign and name of a site. Built from elements, not from HTML text, so a name can never run as code. */
function siteIcon({ properties: p }: Site, chosen: boolean) {
  const box = document.createElement("div");
  const sign = document.createElement("span");
  const name = document.createElement("span");
  const [shape, colour] = LEVEL_LOOK[p.level ?? "depot"];
  box.className = "map-site" + (chosen ? " map-site-chosen" : "");
  sign.className = `map-sign ${colour}`;
  sign.textContent = shape;
  name.textContent = p.name;
  box.append(sign, name);
  return L.divIcon({ html: box, className: "", iconSize: [92, 42], iconAnchor: [46, 14] });
}

/** Leaflet only notices when the window changes size. Watch the map itself, and show the whole network again. */
function FitToSize({ bounds }: { bounds: L.LatLngBounds }) {
  const map = useLeaflet();
  useEffect(() => {
    const watcher = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
      map.fitBounds(bounds, { animate: false });
    });
    watcher.observe(map.getContainer());
    return () => watcher.disconnect();
  }, [map, bounds]);
  return null;
}

function Drawing({ data, trucks, chosen, onChoose }: {
  data: MapLayers; trucks: Map<string, number>; chosen: string; onChoose: (id: string) => void;
}) {
  const bounds = useMemo(() => L.latLngBounds(data.sites.features.map((s) => place(s.geometry.coordinates))).pad(0.12), [data.sites]);
  return (
    <MapContainer
      crs={L.CRS.Simple} // a flat grid: these places do not exist on a real map
      bounds={bounds} maxBounds={bounds.pad(0.3)} zoomSnap={0.1} minZoom={0} maxZoom={5}
      scrollWheelZoom={false} trackResize={false} attributionControl={false}
      className="h-[55vh] min-h-80 rounded-lg border border-line lg:h-[70vh]"
    >
      <FitToSize bounds={bounds} />
      {data.roads.features.map((road) => {
        const id = `road:${roadId(road)}`;
        const line = road.geometry.coordinates.map(place);
        const count = trucks.get(roadId(road)) ?? 0;
        const look = ROAD_LOOK[roadState(road)];
        return (
          <Fragment key={id}>
            {count > 0 && <Polyline key={count} positions={line} interactive={false} pathOptions={{ color: TRIP_COLOUR, weight: 5 + 1.5 * count }} />}
            <Polyline positions={line} interactive={false} pathOptions={{ ...look, dashArray: look.dashArray ?? "", weight: look.weight + (chosen === id ? 3 : 0) }} />
            <Polyline positions={line} pathOptions={{ opacity: 0, weight: 22 }} eventHandlers={{ click: () => onChoose(id) }} />
          </Fragment>
        );
      })}
      {data.sites.features.map((site) => {
        const id = `site:${site.properties.code}`;
        return (
          <Marker key={id} position={place(site.geometry.coordinates)} icon={siteIcon(site, chosen === id)}
            title={site.properties.name}
            eventHandlers={{
              click: () => onChoose(id),
              keypress: (event) => { if (event.originalEvent.key === "Enter") onChoose(id); },
            }} />
        );
      })}
    </MapContainer>
  );
}

function Legend() {
  return (
    <div className="mt-3 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
      <div>
        <p className="text-muted">Highest chance that a supply runs out in 7 days</p>
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
          {Object.values(LEVEL_LOOK).map(([shape, colour, text]) => <li key={text}><span aria-hidden="true" className={colour}>{shape}</span> {text}</li>)}
        </ul>
      </div>
      <div>
        <p className="text-muted">Roads</p>
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
          {([["Open", ROAD_LOOK.open], [`${formatPercent(RISKY)} or more chance of closing in 3 days`, ROAD_LOOK.risky], ["Closed", ROAD_LOOK.closed],
            ["Planned trucks (wider = more)", { color: TRIP_COLOUR, weight: 9, dashArray: undefined }]] as const).map(([text, look]) => (
            <li key={text} className="flex items-center gap-2">
              <svg aria-hidden="true" width="28" height="10"><line x1="0" x2="28" y1="5" y2="5" stroke={look.color} strokeWidth={look.weight} strokeDasharray={look.dashArray} /></svg>
              {text}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="mt-3 space-y-1.5 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-4"><dt className="text-muted">{label}</dt><dd className="text-right font-medium">{value}</dd></div>
      ))}
    </dl>
  );
}

function SitePanel({ site: { properties: p }, trucks }: { site: Site; trucks: number }) {
  if (p.kind !== "forward")
    return (
      <>
        <h2 className="text-lg font-semibold">{p.name}</h2>
        <Facts rows={[["Type", p.kind === "central" ? "Central depot" : "Regional depot"], ["Height", `${formatNumber(p.elevation_m)} m`]]} />
      </>
    );
  return (
    <>
      <h2 className="text-lg font-semibold">{p.name}</h2>
      {p.level === null ? <p className="mt-1 text-sm">Risk not calculated yet</p>
        : p.level === "ok" ? <p className="mt-1 text-sm font-medium"><span aria-hidden="true" className="text-ok">●</span> No supply at 50% or more</p>
        : <p className="mt-1"><Severity level={p.level} /></p>}
      <Facts rows={[
        ["Supplies at risk", p.supplies_at_risk ?? "–"],
        ["Most urgent", p.shortage_supply === null || p.shortage_chance_7_days === null ? "–" : `${p.shortage_supply}, ${formatPercent(p.shortage_chance_7_days)} in 7 days`],
        ["Lowest stock", p.lowest_supply === null || p.lowest_days_of_supply === null ? "–" : `${p.lowest_supply}, ${formatNumber(p.lowest_days_of_supply)} days`],
        ["Trucks in this plan", trucks],
        ["Height", `${formatNumber(p.elevation_m)} m`],
      ]} />
      <Link to={`/alerts?site=${p.code}`} className="mt-3 inline-block text-sm font-medium text-brand underline">See alerts for {p.name}</Link>
    </>
  );
}

function RoadPanel({ road, trucks }: { road: Road; trucks: number }) {
  const p = road.properties;
  return (
    <>
      <h2 className="text-lg font-semibold">Road {p.name}</h2>
      <Facts rows={[
        ["Last report", p.last_report === null ? "None" : `${p.closed_at_last_report ? "Closed" : "Open"}, ${formatDay(p.last_report)}`],
        ["Trucks in this plan", trucks],
        ["Length", `${formatNumber(p.distance_km)} km`],
        ["Steepest part", `${formatNumber(p.steepest_pct)}%`],
        ["Highest point", `${formatNumber(p.max_elevation_m)} m`],
      ]} />
      <p className="mt-3 text-sm"><span className="font-medium">If it closes:</span> {p.if_closed}</p>
      {p.risk?.length ? (
        <table className="mt-3 w-full text-sm">
          <thead className="border-b border-line text-left text-muted">
            <tr><th className="py-1 font-medium">Day</th><th className="py-1 text-right font-medium">Chance closed</th><th className="py-1 text-right font-medium">Delay if open</th></tr>
          </thead>
          <tbody>
            {p.risk.map((r) => (
              <tr key={r.day}>
                <td className="py-0.5">{formatDay(r.day)}</td>
                <td className="py-0.5 text-right tabular-nums">{formatPercent(r.closure_chance, 1)}</td>
                <td className="py-0.5 text-right tabular-nums">{r.delay_hours_if_open.toFixed(1)} h</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <p className="mt-3 text-sm text-muted">The closure risk has not been calculated yet.</p>}
    </>
  );
}

export default function MapPage() {
  const [params, setParams] = useSearchParams(); // ?plan=38&show=site:F1
  const plans = usePlans();
  const wanted = params.get("plan");
  const usual = firstPlan(plans.data ?? []);
  const plan = wanted === "none" ? undefined : (plans.data?.find((p) => String(p.id) === wanted) ?? usual);
  const layers = useMap(plans.data && ((plan ?? usual)?.id ?? null)); // no request before the list of plans is known
  const chosen = params.get("show") ?? "";

  function change(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next, { replace: true });
  }

  return (
    <div className="max-w-7xl">
      <h1 className="text-2xl font-semibold">Map</h1>
      <p className="mt-1 text-muted">An invented flat map. These places do not exist.</p>
      <Loaded query={plans} what="the list of plans">
        {(list) => (
          <Loaded query={layers} what="the map">
            {(data) => {
              const trips = plan ? (data.trips.find((t) => t.plan_id === plan.id)?.features ?? []) : [];
              const trucks = trucksPerRoad(data.roads.features, trips);
              const site = data.sites.features.find((s) => `site:${s.properties.code}` === chosen);
              const road = data.roads.features.find((r) => `road:${roadId(r)}` === chosen);
              return (
                <>
                  <div className="mt-5 mb-4 grid max-w-2xl gap-3 sm:grid-cols-2">
                    <Pick label="Delivery plan" value={plan ? String(plan.id) : "none"} onChange={(v) => change("plan", v)}
                      options={[...list.map((p): [string, string] => [String(p.id), `${STRATEGY[p.strategy]} (${p.id}, ${p.status})`]), ["none", "Do not show a plan"]]} />
                    <Pick label="Site or road" value={site || road ? chosen : ""} all="Choose, or click on the map" onChange={(v) => change("show", v)}
                      options={[...data.sites.features.map((s): [string, string] => [`site:${s.properties.code}`, s.properties.name]),
                        ...data.roads.features.map((r): [string, string] => [`road:${roadId(r)}`, `Road ${r.properties.name}`])]} />
                  </div>
                  <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
                    <div className="isolate min-w-0">
                      <Drawing data={data} trucks={trucks} chosen={chosen} onChoose={(id) => change("show", id)} />
                      <Legend />
                    </div>
                    <section aria-label="Details" aria-live="polite" className="self-start rounded-lg border border-line bg-card p-4">
                      {site ? <SitePanel site={site} trucks={trips.filter((t) => t.properties.stops?.includes(site.properties.name)).length} />
                        : road ? <RoadPanel road={road} trucks={trucks.get(roadId(road)) ?? 0} />
                        : <p className="text-sm text-muted">Choose a site or a road to see its details.</p>}
                    </section>
                  </div>
                  <p className="mt-4 text-xs text-muted">{data.data}</p>
                </>
              );
            }}
          </Loaded>
        )}
      </Loaded>
    </div>
  );
}
