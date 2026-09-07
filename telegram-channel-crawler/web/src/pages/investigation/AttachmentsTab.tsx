/**
 * What this channel attached to its posts, and what OCR read out of the pictures.
 *
 * Installers are called out: an APK in a betting channel is an unvetted app somebody was
 * asked to install, not a photo.
 */
import { useEffect, useState } from "react";
import type { ChannelEvidence, MediaItem } from "@/lib/api";
import { investigation } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, EmptyState, HALF_PANEL_HEIGHT, Loading, Metric, MetricRow,
  Mono, ScrollArea, Table, type Column,
} from "@/components";

/** Extensions that install or execute something. Names only — never used to decide what a
 *  file IS, only whether it is worth calling out. */
const INSTALLER = /\.(apk|exe|msi|bat|cmd|scr|dmg|pkg|deb|rpm|jar|sh)$/i;

function size(bytes: number | null | undefined): string {
  if (!bytes) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let n = bytes;
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i += 1; }
  return `${n.toFixed(n < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

/** How many pictures the gallery draws before asking. */
const GALLERY_PAGE = 60;

export function AttachmentsTab({ channelId, username }: {
  channelId: number;
  username: string | null;
}) {
  const [media, setMedia] = useState<MediaItem[] | null>(null);
  const [evidence, setEvidence] = useState<ChannelEvidence | null>(null);
  const [shown, setShown] = useState(GALLERY_PAGE);

  useEffect(() => {
    setMedia(null);
    setShown(GALLERY_PAGE);
    investigation.media(channelId, 300).then((r) => setMedia(r.items)).catch(() => setMedia([]));
    investigation.evidence(channelId).then(setEvidence).catch(() => setEvidence(null));
  }, [channelId]);

  if (media === null) return <Loading label="Reading the attachments" />;

  const counts: Record<string, number> = {};
  for (const m of media) counts[m.kind ?? "other"] = (counts[m.kind ?? "other"] ?? 0) + 1;
  const files = media.filter((m) => m.kind === "file" || m.kind === "audio");
  const installers = files.filter((f) => INSTALLER.test(f.file_name ?? ""));
  const images = evidence?.images ?? [];
  const withText = images.filter((i) => (i.ocr_text ?? "").trim());

  const fileColumns: Column<MediaItem>[] = [
    {
      key: "name",
      header: "File",
      render: (f) => (
        <div>
          <Mono className="text-ink-body">{f.file_name || "(no filename)"}</Mono>
          {INSTALLER.test(f.file_name ?? "") && (
            <div className="mt-0.5 text-sm text-risk-high-text">installer / executable</div>
          )}
        </div>
      ),
    },
    { key: "type", header: "Type", render: (f) => f.mime_type || f.detail || "—" },
    { key: "size", header: "Size", align: "right", width: "100px", render: (f) => size(f.file_size) },
    { key: "date", header: "Posted", width: "140px",
      render: (f) => (f.message_date ?? "").slice(0, 16) || "—" },
    {
      key: "open", header: "", width: "70px",
      render: (f) =>
        username ? (
          <a href={`https://t.me/${username}/${f.msg_id}`} target="_blank" rel="noreferrer"
             className="text-accent-link hover:text-ink-head">open</a>
        ) : null,
    },
  ];

  return (
    <div className="space-y-5">
      {media.length === 0 ? (
        <Card className="p-6">
          <EmptyState kind="crawl" title="No attachments"
                      detail="Nothing was attached to the stored messages: this channel is text only." />
        </Card>
      ) : (
        <>
          <MetricRow>
            {Object.entries(counts).slice(0, 4).map(([kind, n]) => (
              <Metric key={kind} label={kind} value={n} />
            ))}
          </MetricRow>

          {installers.length > 0 && (
            <Banner tone="error">
              {installers.length} installer/executable file(s) were distributed by this channel.
              Treat that as an app-distribution finding, not just media.
            </Banner>
          )}

          <Card className="p-4">
            <CardHeader title={`Documents & files (${files.length})`} />
            <div className="mt-3">
              <Table
                columns={fileColumns}
                rows={files}
                rowKey={(f) => f.msg_id}
                maxHeight={HALF_PANEL_HEIGHT}
                empty={
                  <EmptyState
                    kind="crawl"
                    title="No downloadable files"
                    detail="The media here is photos, videos and stickers only, nothing a member could download and run."
                  />
                }
              />
            </div>
          </Card>
        </>
      )}

      <Card className="p-4">
        <CardHeader
          title={`Images (${images.length})`}
          action={
            <span className="text-sm text-ink-faint">{withText.length} carry readable text</span>
          }
        />
        <p className="pt-2 text-sm text-ink-faint">
          OCR text is <span className="text-ink-body">machine-read, not evidence</span>. The
          content hash is shown so the original can be opened and checked.
        </p>
        {images.length === 0 ? (
          <div className="mt-3">
            <EmptyState kind="crawl" title="No images stored"
                        detail="Either the channel posted none, or the fetch that read it skipped attachments." />
          </div>
        ) : (
          <ScrollArea className="mt-3 grid grid-cols-2 gap-3 pr-1 sm:grid-cols-3 lg:grid-cols-4">
            {images.slice(0, shown).map((img) => (
              <figure key={img.sha256} className="rounded border border-surface-line bg-surface-page p-2">
                <img
                  // 320px, not the original: this gallery is 475 pictures on a busy
                  // channel, and the originals average ~190 kB each.
                  src={`/api/blobs/${img.sha256}?box=320`}
                  alt=""
                  loading="lazy"
                  className="h-32 w-full rounded-sm object-cover"
                />
                <figcaption className="mt-1.5 space-y-1">
                  <Mono className="block truncate text-ink-faint" >{img.sha256.slice(0, 16)}…</Mono>
                  <span className="block text-sm text-ink-faint">
                    posted {img.posted_times}×
                    {img.also_channels > 1 && ` · in ${img.also_channels} channels`}
                  </span>
                  {(img.ocr_text ?? "").trim() && (
                    <span className="block max-h-16 overflow-y-auto text-sm text-ink-muted">
                      {img.ocr_text}
                    </span>
                  )}
                </figcaption>
              </figure>
            ))}
          </ScrollArea>
        )}
        {images.length > shown && (
          <Button className="mt-3" onClick={() => setShown(shown + GALLERY_PAGE)}>
            Show {Math.min(GALLERY_PAGE, images.length - shown)} more of {images.length}
          </Button>
        )}
      </Card>
    </div>
  );
}
