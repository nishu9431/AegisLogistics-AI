/** Joins the history and the forecast into one row per day, ready for the chart. */
import type { Forecast } from "../api/queries";

export type ChartDay = {
  day: string;
  used?: number;
  short?: number; // use on a day when the stock ran out: the real need was higher
  middle?: number;
  range?: [number, number];
};

export const chartDays = (f: Forecast): ChartDay[] => [
  ...f.history.map((d) => ({ day: d.day, used: d.issued, ...(d.stockout && { short: d.issued }) })),
  ...f.daily.map((d) => ({ day: d.day, middle: d.middle, range: [d.low, d.high] as [number, number] })),
];
