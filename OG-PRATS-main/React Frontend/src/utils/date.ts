/**
 * `Date.prototype.toISOString().slice(0, 10)` returns the UTC calendar
 * date, not the browser's local calendar date. For a user in IST
 * (UTC+5:30), that means the roughly 5.5 hours after local midnight
 * report as the PREVIOUS day. This mattered in two concrete places that
 * both need to agree: the date a report is recorded as submitted on
 * (ComplaintDetailsPage), and the default "today" the Daily Reports page
 * opens to. `localDateIso` fixes both by reading the local
 * year/month/day fields directly instead of round-tripping through UTC.
 */
export function localDateIso(date: Date = new Date()): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

/** "30 min", "1h", "3h", "12h" -- consistent short form for a re-verification
 * check interval, wherever minutes need to be shown to a person rather
 * than passed to an API. */
export function formatIntervalMinutes(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const hours = minutes / 60;
  return Number.isInteger(hours) ? `${hours}h` : `${hours.toFixed(1)}h`;
}
