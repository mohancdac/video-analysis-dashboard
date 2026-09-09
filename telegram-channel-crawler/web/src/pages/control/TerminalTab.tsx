/**
 * The machine's own logs, followed live. Admin only.
 *
 * Four panes because these are four different questions, and a single merged stream answers
 * none of them well: who called what, what broke, whether results reached the tracking tool,
 * and what the old console said. The API decides which streams exist and what each is for
 * (`adapters/diagnostics.STREAMS`); this page draws whatever it is told, so a stream added
 * there appears here with its caption and needs nothing changed on this screen.
 *
 * **No request or response bodies are recorded anywhere in this system, so none appear here.**
 * They carry bearer tokens, login codes, 2FA passwords and the evidence itself. What these
 * panes show is metadata: address, method, path, status, and what the machine said while
 * serving it.
 *
 * **Closed panes do not poll.** Each open pane is a request every two seconds against a box
 * whose job is the crawl, so they open one at a time by choice rather than all at once by
 * default -- the same reason the worker logs are collapsed until asked for.
 */
import { useEffect, useState } from "react";
import { diagnostics, type DiagnosticStream } from "@/lib/api";
import { Banner, Button, Card, CardHeader, Loading, LogTail, Mono } from "@/components";

export function TerminalTab() {
  const [streams, setStreams] = useState<DiagnosticStream[] | null>(null);
  const [failed, setFailed] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set(["api"]));

  useEffect(() => {
    diagnostics.streams()
      .then((answer) => { setStreams(answer.streams); setFailed(""); })
      .catch((error) => setFailed(error instanceof Error ? error.message : "Could not read the log list."));
  }, []);

  const toggle = (stream: string) => {
    setOpen((current) => {
      const next = new Set(current);
      if (!next.delete(stream)) next.add(stream);
      return next;
    });
  };

  if (failed) {
    return (
      <Banner tone="error">
        {failed} These logs are admin only, so a refusal here is usually the account rather
        than the machine.
      </Banner>
    );
  }
  if (streams === null) return <Loading label="Reading what can be followed" />;

  return (
    <div className="space-y-3">
      <p className="text-sm text-ink-faint">
        Live, from what this box already keeps: nginx for requests, the systemd journal for
        everything else. Nothing here is a second copy written for the console, and no request
        or response bodies are recorded anywhere: they carry credentials and evidence.
      </p>

      {streams.map((s) => (
        <Card key={s.stream}>
          <CardHeader
            title={
              <span className="flex flex-wrap items-baseline gap-2">
                {s.label}
                <span className="text-sm font-normal text-ink-faint">{s.asks}</span>
              </span>
            }
            action={
              <Button
                className="h-control-sm px-2.5"
                variant={open.has(s.stream) ? "primary" : "secondary"}
                onClick={() => toggle(s.stream)}
              >
                {open.has(s.stream) ? "Stop following" : "Follow"}
              </Button>
            }
          />
          <div className="space-y-2 p-4">
            <p className="text-sm text-ink-faint">
              {s.note} <Mono>{s.source}</Mono>
            </p>
            {open.has(s.stream) && (
              <LogTail
                src={`/api/diagnostics/${encodeURIComponent(s.stream)}/log`}
                running
                missingNote="Nothing to read here yet. The unit may never have run on this machine, or journalctl may not be readable by the service account."
              />
            )}
          </div>
        </Card>
      ))}
    </div>
  );
}
