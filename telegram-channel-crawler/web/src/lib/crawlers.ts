/**
 * What to call a crawler account on screen.
 *
 * **The session name, and only that.** It is what the worker logs print, what the Control
 * Center lists, and what `worker.py --session` takes, so it is the one name a person here
 * already knows an account by.
 *
 * `accounts.name` is deliberately not shown beside it. It is filled from `me.username or
 * me.id` at login, so it is a Telegram handle -- and for some accounts that handle is all
 * digits (`8703889393`), which reads as a phone number and is not one. The real numbers live
 * in `accounts.json` and are not served to the console at all. Showing a value that looks
 * like a phone number and is not is worse than showing nothing: pinning a job is choosing a
 * particular account, and an identifier the reader misreads is how it goes to the wrong one.
 */
import type { Crawler } from "./api";

export function crawlerName(c: Crawler): string {
  return c.session || c.name;
}
