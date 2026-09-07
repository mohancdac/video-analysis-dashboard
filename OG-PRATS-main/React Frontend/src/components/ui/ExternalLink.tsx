import type { ReactNode } from "react";
import { ExternalLink as ExternalLinkIcon } from "lucide-react";
import { platformMeta } from "./Badges";
import { formatLinkLabel, resolveTelegramLink } from "../../utils/links";

/** A Work Item's target link (website URL, Telegram channel, or any other
 * externally-reachable link) -- opens in a NEW TAB, keeps OG-PRATS open,
 * shows the platform's icon, and displays Telegram links in their short
 * human-readable form (t.me/...) while websites keep their full URL.
 *
 * Telegram is handled as its own case: existing data isn't consistently a
 * full URL (some rows only ever stored a bare invite code or handle), so
 * `target_url` and the fallback label are both tried through
 * `resolveTelegramLink` to build a guaranteed-working https://t.me/...
 * link -- never the raw stored value used directly as href, which breaks
 * for anything without a scheme. */
export function TargetLink({ url, platform, fallbackLabel }: { url: string | null; platform: string; fallbackLabel: string }) {
  const meta = platformMeta(platform);

  if (platform === "telegram") {
    const resolved = resolveTelegramLink(url) ?? resolveTelegramLink(fallbackLabel);
    if (resolved) {
      return (
        <a
          href={resolved.href} target="_blank" rel="noopener noreferrer" className="external-link" title={resolved.href}
          onClick={(e) => e.stopPropagation()}
        >
          <span className="external-link-platform-icon">{meta.icon}</span>
          <span className="external-link-text">{resolved.label}</span>
          <ExternalLinkIcon size={11} />
        </a>
      );
    }
  }

  if (!url) {
    return (
      <span className="platform-tag">
        {meta.icon}
        {fallbackLabel}
      </span>
    );
  }
  return (
    <a
      href={url} target="_blank" rel="noopener noreferrer" className="external-link" title={url}
      onClick={(e) => e.stopPropagation()}
    >
      <span className="external-link-platform-icon">{meta.icon}</span>
      <span className="external-link-text">{formatLinkLabel(url)}</span>
      <ExternalLinkIcon size={11} />
    </a>
  );
}

/** Generic external link (Google Drive report, arbitrary reference link,
 * etc.) -- same new-tab + icon treatment, no platform icon. */
export function PlainExternalLink({ url, children }: { url: string; children: ReactNode }) {
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="external-link">
      <span className="external-link-text">{children}</span>
      <ExternalLinkIcon size={11} />
    </a>
  );
}
