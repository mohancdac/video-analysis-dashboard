/**
 * Every signal the classifier scored, in the order it weighted them.
 *
 * A score with no reasoning asks the reader to take the machine's word for it, which is
 * exactly what an analyst is here to check.
 */
import type { ChannelDetail } from "@/lib/api";
import { Banner, Card, CardHeader, EmptyState, Mono, ScrollArea, SeverityBadge } from "@/components";

export function WhyFlagged({ channel }: { channel: ChannelDetail }) {
  const reasons = channel.classifier_reasons ?? [];
  const total = reasons.reduce((sum, r) => sum + (r.points ?? 0), 0);

  return (
    <div className="grid gap-5 lg:grid-cols-[3fr_2fr]">
      <Card className="p-4">
        <CardHeader title="Scored signals" />
        <p className="pt-3 text-sm text-ink-faint">
          Highlighted words are the exact terms matched in this channel's messages.
        </p>
        <ScrollArea className="mt-3 space-y-2.5 pr-1">
          {reasons.length === 0 ? (
            <EmptyState
              kind="crawl"
              title="Nothing was scored"
              detail="The classifier recorded no signals. Usually this means there were no messages to read: a restricted or image-only channel returns nothing to score."
            />
          ) : (
            reasons.map((r, i) => (
              <div key={i} className="rounded border border-surface-line bg-surface-page p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge severity={r.severity} />
                  {r.category && (
                    <span className="text-md font-semibold text-ink-body">{r.category}</span>
                  )}
                  {r.points !== undefined && (
                    <span className="ml-auto font-mono text-xs text-ink-faint">
                      +{r.points}
                    </span>
                  )}
                </div>
                {r.detail && <p className="mt-1.5 text-base text-ink-muted">{r.detail}</p>}
                {r.matched && r.matched.length > 0 && (
                  <p className="mt-1.5 flex flex-wrap gap-1">
                    {r.matched.map((m) => (
                      <Mono key={m} className="rounded-sm bg-risk-med-fill px-1 text-risk-med-text">
                        {m}
                      </Mono>
                    ))}
                  </p>
                )}
              </div>
            ))
          )}
        </ScrollArea>
        {reasons.length > 0 && (
          <p className="mt-3 text-sm text-ink-faint">
            Total <span className="text-ink-body">{total} points</span> → capped risk score{" "}
            {channel.classifier_score ?? 0}/100.
          </p>
        )}
      </Card>

      <div className="space-y-5">
        <Card className="p-4">
          <CardHeader title="Channel facts" />
          <dl className="mt-3 space-y-1.5 text-base">
            <Fact label="Crawl status" value={channel.crawl_status ?? "—"} />
            <Fact label="Language" value={channel.language ?? "Unknown"} />
            <Fact label="Members" value={(channel.member_count ?? 0).toLocaleString()} />
            <Fact label="First seen" value={(channel.first_seen ?? "").slice(0, 10) || "—"} />
            <Fact label="Last crawled" value={(channel.last_crawled ?? "").slice(0, 16) || "never"} />
            {channel.aliases.length > 0 && (
              <Fact label="Also known as" value={channel.aliases.map((a) => `@${a}`).join(", ")} />
            )}
          </dl>
          {channel.targets_india && (
            <Banner tone="notice">
              <span className="font-semibold">Targets an Indian audience</span>
              {channel.india_signals.length > 0 && <>: {channel.india_signals.join(", ")}</>}
            </Banner>
          )}
          {channel.description && (
            <details className="mt-3">
              <summary className="cursor-pointer text-md text-ink-body">
                Channel description
              </summary>
              <p className="mt-2 whitespace-pre-wrap text-base text-ink-muted">
                {channel.description}
              </p>
            </details>
          )}
        </Card>

        <Card className="p-4">
          <CardHeader title="Operators & infrastructure" />
          <p className="pt-3 text-sm text-ink-faint">
            A shared operator or bot is strong same-owner evidence.
          </p>
          <div className="mt-3 space-y-3">
            <div>
              <h3 className="text-md font-semibold text-ink-body">Admins / owners</h3>
              {channel.admins.length === 0 ? (
                <p className="mt-1 text-sm text-ink-faint">
                  None captured,the channel hides them.
                </p>
              ) : (
                <ul className="mt-1 space-y-1">
                  {channel.admins.map((a, i) => (
                    <li key={i} className="text-base text-ink-muted">
                      {a.username ? (
                        <a href={`https://t.me/${a.username}`} target="_blank" rel="noreferrer"
                           className="text-accent-link hover:text-ink-head">@{a.username}</a>
                      ) : (
                        <Mono>{a.display_name || a.tg_user_id}</Mono>
                      )}
                      {a.role === "creator" ? ", owner" : ", admin"}
                      {a.also_channels ? ` · also in ${a.also_channels} channel(s)` : ""}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {channel.bots.length > 0 && (
              <div>
                <h3 className="text-md font-semibold text-ink-body">Bots</h3>
                <ul className="mt-1 space-y-1">
                  {channel.bots.map((b) => (
                    <li key={b.username} className="text-base text-ink-muted">
                      <a href={`https://t.me/${b.username}`} target="_blank" rel="noreferrer"
                         className="text-accent-link hover:text-ink-head">@{b.username}</a>
                      {" · "}{b.mention_count ?? 0}×
                      {b.also_channels ? ` · also in ${b.also_channels} channel(s)` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-32 shrink-0 text-ink-faint">{label}</dt>
      <dd className="min-w-0 break-words text-ink-body">{value}</dd>
    </div>
  );
}
