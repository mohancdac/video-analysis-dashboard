/** Website links show in full ("https://example.com" -- protocol and all);
 * Telegram links show as a short, human-readable handle
 * ("t.me/+gh3grtvchxw3mzbl") instead of the raw URL, and telegram.me is
 * normalized to the shorter t.me form the platform itself uses. Any URL
 * that fails to parse is returned unchanged rather than thrown away. */
export function formatLinkLabel(url: string): string {
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.replace(/^www\./, "");
    if (host === "t.me" || host === "telegram.me") {
      return `t.me${parsed.pathname}${parsed.search}`;
    }
    return url;
  } catch {
    return url;
  }
}

const TELEGRAM_HOST_PREFIX_RE = /^(https?:\/\/)?(www\.)?(t\.me|telegram\.me)\//i;

/** Existing Telegram Work Items were entered through more than one path
 * over time -- some hold a full URL ("https://t.me/+abc123"), some only
 * ever got the bare invite code or handle stored ("+abc123",
 * "reddyvipnet", "@reddyvipnet") with no scheme or domain at all.
 *
 * `new URL(rawValue)` THROWS for every one of those bare forms (confirmed
 * directly: `new URL("+abc123")` and `new URL("reddyvipnet")` both throw
 * "Invalid URL") -- so `formatLinkLabel` fell through to returning the raw
 * garbled string, and worse, using that same raw value directly as an
 * `<a href>` produced a broken IN-APP relative link instead of opening
 * Telegram, since the browser has no scheme to resolve it against.
 *
 * This builds a guaranteed-correct `https://t.me/<handle>` link and a
 * clean `t.me/<handle>` label from whatever form is actually stored --
 * without ever touching the stored value itself. Returns null only when
 * there is truly no usable handle in the string at all. */
export function resolveTelegramLink(rawValue: string | null | undefined): { href: string; label: string } | null {
  if (!rawValue) return null;
  let handle = rawValue.trim();
  if (!handle) return null;

  handle = handle.replace(TELEGRAM_HOST_PREFIX_RE, ""); // strip a t.me/telegram.me URL down to its path, scheme optional
  handle = handle.replace(/^@/, ""); // "@channel" is the same handle as "channel"
  handle = handle.replace(/^\/+/, "").replace(/\/+$/, "");

  if (!handle) return null;
  return { href: `https://t.me/${handle}`, label: `t.me/${handle}` };
}
