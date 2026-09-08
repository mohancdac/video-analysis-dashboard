/**
 * What to call a crawler account on screen.
 *
 * **The session name, not `name`.** `accounts.name` holds whatever was recorded when the
 * account was added, and that is two different kinds of thing across one fleet: a Telegram
 * username for some (`Shinchan9802`), a bare phone number for others (`8703889393`). Neither
 * is what anybody calls these accounts anywhere else -- the worker logs, the Control Center
 * and `worker.py --session` all use the session, so a picker offering "8703889393" asks the
 * reader to translate, and a wrong translation pins a job to the wrong account.
 *
 * The account's own name follows in brackets when it adds something, because it is the string
 * that appears in Telegram's own security emails and is worth recognising.
 */
import type { Crawler } from "./api";

export function crawlerName(c: Crawler): string {
  if (!c.session) return c.name;
  return c.name && c.name !== c.session ? `${c.session} (${c.name})` : c.session;
}
