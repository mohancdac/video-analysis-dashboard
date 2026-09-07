/**
 * The stored posts, with the classifier's matched terms marked.
 *
 * The text is the message as the channel published it. The crawler keeps a separate
 * extraction text carrying URLs hidden in buttons; showing that would put words on screen the
 * channel never posted.
 */
import { useEffect, useMemo, useState } from "react";
import type { ChannelDetail, MediaItem, Message } from "@/lib/api";
import { investigation } from "@/lib/api";
import {
  Card, CardHeader, Checkbox, EmptyState, Field, Highlight, Loading, Mono, PANEL_HEIGHT,
  ScrollArea, Select,
} from "@/components";

const WINDOWS = [300, 1000, 3000];

export function MessagesTab({ channel }: { channel: ChannelDetail }) {
  const [limit, setLimit] = useState(300);
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [total, setTotal] = useState(0);
  const [media, setMedia] = useState<Record<number, MediaItem>>({});
  const [needle, setNeedle] = useState("");
  const [mediaOnly, setMediaOnly] = useState(false);

  useEffect(() => {
    setMessages(null);
    investigation
      .messages(channel.channel_id, limit)
      .then((r) => { setMessages(r.items); setTotal(r.total); })
      .catch(() => setMessages([]));
    investigation
      .media(channel.channel_id, limit)
      .then((r) => setMedia(Object.fromEntries(r.items.map((m) => [m.msg_id, m]))))
      .catch(() => setMedia({}));
  }, [channel.channel_id, limit]);

  // The words the score was derived from, so a reader can see why a message counted.
  const terms = useMemo(
    () => (channel.classifier_reasons ?? []).flatMap((r) => r.matched ?? []),
    [channel.classifier_reasons],
  );

  if (messages === null) return <Loading label="Reading the messages" />;

  const shown = messages.filter(
    (m) =>
      (!needle || (m.text ?? "").toLowerCase().includes(needle.toLowerCase())) &&
      (!mediaOnly || m.has_media),
  );

  return (
    <Card className="p-4">
      <CardHeader
        title="Messages"
        action={
          <span className="text-sm text-ink-faint">
            {shown.length.toLocaleString()} of {messages.length.toLocaleString()} loaded ·{" "}
            {total.toLocaleString()} stored
          </span>
        }
      />

      <div className="mt-3 grid gap-3 sm:grid-cols-[2fr_1fr_1fr]">
        <Field label="Filter messages containing…" value={needle}
               onChange={(e) => setNeedle(e.target.value)} placeholder="upi, withdraw, a domain" />
        <Select
          label="How many to load"
          value={String(limit)}
          onChange={(e) => setLimit(Number(e.target.value))}
          options={WINDOWS.filter((w) => w <= Math.max(total, WINDOWS[0]!)).map((w) => ({
            value: String(w),
            label: `${w.toLocaleString()} newest`,
          }))}
        />
        <div className="flex items-end pb-2">
          <Checkbox label="Only with an attachment" checked={mediaOnly}
                    onChange={(e) => setMediaOnly(e.target.checked)} />
        </div>
      </div>

      <ScrollArea height={PANEL_HEIGHT + 120} className="mt-3 space-y-2 pr-1">
        {shown.length === 0 ? (
          <EmptyState
            kind={messages.length === 0 ? "crawl" : "query"}
            title={messages.length === 0 ? "Nothing stored" : "No message matches"}
            detail={
              messages.length === 0
                ? "No messages are stored for this channel. It may be restricted, empty, or not yet crawled."
                : `No message among the ${messages.length.toLocaleString()} loaded contains that.`
            }
          />
        ) : (
          shown.map((m) => {
            const attached = media[m.message_id];
            return (
              <article key={m.message_id}
                       className="rounded border border-surface-line bg-surface-page p-2.5">
                <div className="flex flex-wrap items-center gap-2 text-sm text-ink-faint">
                  <Mono>#{m.message_id}</Mono>
                  <span>{m.date ?? "date unknown"}</span>
                  {attached && (
                    <span className="text-ink-muted">
                      {attached.kind}
                      {attached.file_name ? ` · ${attached.file_name}` : ""}
                    </span>
                  )}
                  {!attached && m.has_media && <span className="text-ink-muted">attachment</span>}
                  {channel.username && (
                    <a href={`https://t.me/${channel.username}/${m.message_id}`}
                       target="_blank" rel="noreferrer"
                       className="ml-auto text-accent-link hover:text-ink-head">open</a>
                  )}
                </div>
                <p className="mt-1.5 whitespace-pre-wrap break-words font-mono text-xs text-ink-body">
                  {m.text ? (
                    <Highlight text={m.text} terms={needle ? [...terms, needle] : terms} />
                  ) : (
                    <span className="text-ink-faint">[no text, attachment only]</span>
                  )}
                </p>
              </article>
            );
          })
        )}
      </ScrollArea>
    </Card>
  );
}
