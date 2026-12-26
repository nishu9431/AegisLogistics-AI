/** One way to write numbers and dates everywhere. */
const number = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 });
const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });
const moment = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

export const formatNumber = (value: number, digits = 1) =>
  digits === 1 ? number.format(value) : value.toLocaleString("en-GB", { maximumFractionDigits: digits });
export const formatPercent = (share: number, digits = 0) => `${(share * 100).toFixed(digits)}%`;
/** A calendar day such as "2025-12-31". */
export const formatDay = (value: string) => day.format(new Date(value));
const shortDay = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
/** For chart axes: "31 Dec". */
export const formatShortDay = (value: string) => shortDay.format(new Date(value));
/** A moment such as "2026-01-01T09:30:00Z", in the reader's own time zone. */
export const formatMoment = (value: string) => moment.format(new Date(value));
