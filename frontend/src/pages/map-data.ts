/** Calculations for the map, kept apart from the drawing so they are easy to test. */
import type { MapLayers } from "../api/queries";

export type Site = MapLayers["sites"]["features"][number];
export type Road = MapLayers["roads"]["features"][number];
export type Trip = MapLayers["trips"][number]["features"][number];
type Point = [number, number];

export const RISKY = 0.1; // closure chance within 3 days from which a road is highlighted
export const roadId = (road: Road) => `${road.properties.from}-${road.properties.to}`;

/** The map is a flat grid in km. Leaflet wants [up, right], the server sends [right, up]. */
export const place = ([x, y]: Point): Point => [y, x];

export type RoadState = "closed" | "risky" | "open";
export function roadState({ properties: p }: Road): RoadState {
  if (p.closed_at_last_report) return "closed";
  return (p.highest_chance_3_days ?? 0) >= RISKY ? "risky" : "open";
}

const piece = (a: Point, b: Point) => [a.join(), b.join()].sort().join(" ");
const pieces = (line: Point[]) => line.slice(1).map((point, i) => piece(line[i]!, point));

/** How many trucks use each road. Driving out and back on the same road counts as one truck. */
export function trucksPerRoad(roads: Road[], trips: Trip[]): Map<string, number> {
  const used = trips.map((trip) => new Set(pieces(trip.geometry.coordinates)));
  return new Map(roads.map((road) => {
    const first = pieces(road.geometry.coordinates)[0]!;
    return [roadId(road), used.filter((trip) => trip.has(first)).length];
  }));
}
