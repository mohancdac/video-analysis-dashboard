/**
 * The crawl knobs, and the whole-dataset re-score.
 *
 * The bounds come from the server, which reads them from `crawl_limits.TUNABLES` — the one
 * place they are declared. A form with its own min and max would let somebody save a value
 * the policy then clamps, and be told a number the worker never used.
 */
import { useEffect, useState } from "react";
import type { Tunable } from "@/lib/api";
import { control } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, Checkbox, Field, Loading, ScrollArea,
} from "@/components";

export function TuningTab({ onNotify }: {
  onNotify: (tone: "ok" | "error", text: string) => void;
}) {
  const [tunables, setTunables] = useState<Tunable[] | null>(null);
  const [overrides, setOverrides] = useState<string | null>(null);
  const [values, setValues] = useState<Record<string, number | boolean>>({});
  const [busy, setBusy] = useState(false);

  const load = () =>
    control.tuning().then((r) => {
      setTunables(r.tunables);
      setOverrides(r.overrides);
      setValues(Object.fromEntries(
        r.tunables.filter((t) => t.value !== null).map((t) => [t.key, t.value as number | boolean]),
      ));
    });

  useEffect(() => { load().catch(() => setTunables([])); }, []);

  if (!tunables) return <Loading label="Reading the tunables" />;

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <CardHeader title="Crawl tuning" />
        <Banner tone="notice">
          These are read at worker startup. Saving affects <span className="font-semibold">newly
          started</span> workers; the ones already running keep the values they launched with.
        </Banner>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {tunables.map((t) =>
            t.kind === "bool" ? (
              <Checkbox
                key={t.key}
                label={t.key}
                hint={t.note}
                checked={Boolean(values[t.key])}
                onChange={(e) => setValues({ ...values, [t.key]: e.target.checked })}
              />
            ) : (
              <Field
                key={t.key}
                label={t.key}
                type="number"
                min={t.minimum ?? undefined}
                max={t.maximum ?? undefined}
                step={t.kind === "float" ? 0.5 : 1}
                value={String(values[t.key] ?? "")}
                onChange={(e) => setValues({ ...values, [t.key]: Number(e.target.value) })}
                hint={
                  t.note
                    ? `${t.note} · ${t.minimum ?? "—"} to ${t.maximum ?? "—"}`
                    : `${t.minimum ?? "—"} to ${t.maximum ?? "—"}`
                }
              />
            ),
          )}
        </div>

        <Button
          variant="primary"
          className="mt-4"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              const result = await control.saveTuning(values);
              const problems = (result as { problems?: string[] }).problems ?? [];
              onNotify(problems.length ? "error" : "ok",
                problems.length
                  ? problems.join(" ")
                  : "Saved. Newly started workers will use these values.");
              await load();
            } catch (error) {
              onNotify("error", error instanceof Error ? error.message : "Could not save.");
            } finally {
              setBusy(false);
            }
          }}
        >
          Save overrides
        </Button>

        {overrides && (
          <details className="mt-4">
            <summary className="cursor-pointer text-md text-ink-body">
              Active overrides file
            </summary>
            <ScrollArea height={200} className="mt-2 rounded border border-surface-line bg-surface-page p-2">
              <pre className="whitespace-pre-wrap font-mono text-xs text-ink-muted">{overrides}</pre>
            </ScrollArea>
          </details>
        )}
      </Card>

      <Card className="p-4">
        <CardHeader title="Re-classify every channel" />
        <p className="pt-2 text-sm text-ink-faint">
          Re-scores every channel from already-stored messages using the current classifier. A
          local pass: no Telegram API calls, safe to run any time.
        </p>
        <Banner tone="warning">
          It <span className="font-semibold">overwrites</span> every channel's risk score and
          evidence in this dataset, with no record of the previous values. An analyst's manual
          override is untouched: it is stored separately and resolved on read, which is the
          whole reason it lives in its own columns.
        </Banner>
        <Button
          className="mt-3"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              const result = await control.reclassify();
              onNotify("ok", `Re-classified ${result.updated ?? "the"} channel(s).`);
            } catch (error) {
              onNotify("error", error instanceof Error ? error.message : "Could not re-classify.");
            } finally {
              setBusy(false);
            }
          }}
        >
          Re-classify all channels
        </Button>
      </Card>
    </div>
  );
}
