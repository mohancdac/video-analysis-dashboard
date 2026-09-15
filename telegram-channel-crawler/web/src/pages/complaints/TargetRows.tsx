/**
 * The channels one complaint names, and what happened to each.
 *
 * Two verdicts per row and they are not the same claim: **the state** is what the crawl has
 * done with the channel, **the delivery** is whether their tool has been told. A row reading
 * `Ready` and `Gave up` is a report that exists here and nowhere else, which is the whole
 * reason this table shows the second column at all.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ComplaintTarget, Crawler } from "@/lib/api";
import { Button, Column, EmptyState, Mono, Pill, Select, Table } from "@/components";
import { crawlerName } from "@/lib/crawlers";
import { DELIVERY_LABEL, DELIVERY_TONE, RETRYABLE, STATE_LABEL, STATE_TONE } from "./states";

/** A timestamp as the console writes them elsewhere: short, local, and never "just now". */
function when(value: string | null | undefined) {
  if (!value) return "—";
  const at = new Date(value);
  return Number.isNaN(at.getTime()) ? "—" : at.toLocaleString();
}

export function TargetRows({ targets, fleet, busy, onResend, onRetry }: {
  targets: ComplaintTarget[];
  /** The crawler roster, for pinning a retry. Empty is fine: the pin is then "any". */
  fleet: Crawler[];
  /** The one row with a request in flight, so a double press cannot queue two jobs. */
  busy: string | null;
  onResend: (channel: string) => void;
  /** Queue this target again, on the account chosen in its own row. */
  onRetry: (raw: string, accountId: number | null) => void;
}) {
  // Per row, not one choice for the whole complaint. The accounts differ in what they can
  // read, how much invite budget they have left and how exposed they already are -- and a
  // complaint's targets are not alike: one may need the account that is already a member,
  // the next may need whichever crawler still has an invite check left this hour.
  const [runOn, setRunOn] = useState<Record<string, string>>({});
  const columns: Column<ComplaintTarget>[] = [
    {
      key: "channel",
      header: "Channel",
      render: (row) => (
        <div>
          {/* What they filed, first and always. Their tool quotes its own string back at us,
              and an identifier we normalised wrongly is unrecoverable without it. */}
          <Mono>{row.raw}</Mono>
          {row.title && <div className="text-sm text-ink-faint">{row.title}</div>}
          {row.rejected_reason && (
            <div className="text-sm text-risk-high-text">{row.rejected_reason}</div>
          )}
        </div>
      ),
    },
    {
      key: "state",
      header: "In the crawl",
      render: (row) => (
        <div className="space-y-1">
          <Pill tone={STATE_TONE[row.state] ?? "quiet"}>
            {STATE_LABEL[row.state] ?? row.state}
          </Pill>
          {/* A filing our own name gate set aside is a request quietly dropped. It must not
              sit here looking like a settled fact about the world. */}
          {row.needs_review && (
            <div className="text-sm text-risk-high-text">a person has to look at this one</div>
          )}
        </div>
      ),
    },
    {
      key: "messages",
      header: "Read",
      align: "right",
      render: (row) => (row.messages ? row.messages.toLocaleString() : "—"),
    },
    {
      key: "delivery",
      header: "Told them",
      render: (row) => (
        <div className="space-y-1">
          <Pill tone={DELIVERY_TONE[row.delivery ?? "not_sent"] ?? "quiet"}>
            {DELIVERY_LABEL[row.delivery ?? "not_sent"] ?? row.delivery}
          </Pill>
          {row.delivery === "delivered" && (
            <div className="text-sm text-ink-faint">{when(row.delivered_at)}</div>
          )}
          {row.delivery === "retrying" && (
            <div className="text-sm text-ink-faint">
              attempt {row.delivery_attempts}, next {when(row.delivery_next_attempt_at)}
            </div>
          )}
          {/* Their words and their status code. It is the only thing anybody will have to go
              on when they ask why a result never arrived. */}
          {row.delivery === "dead" && (
            <div className="text-sm text-risk-high-text">
              {row.delivery_attempts} attempts
              {row.delivery_status ? `, HTTP ${row.delivery_status}` : ""}
              {row.delivery_error ? `: ${row.delivery_error}` : ""}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (row) => (
        <div className="flex items-center justify-end gap-2">
          {/* Before the delivery controls, because it acts on the CRAWL rather than on what
              we told them. An analyst's request overrules the crawl's skip-list without
              asking: a person typed this target, which is the strongest signal we get. */}
          {RETRYABLE.includes(row.state) && (
            <>
              <Select
                label={`Crawler for ${row.raw}`}
                labelHidden
                className="h-control-sm max-w-[11rem] py-0 text-sm"
                value={runOn[row.raw] ?? ""}
                onChange={(e) => setRunOn({ ...runOn, [row.raw]: e.target.value })}
                options={[
                  { value: "", label: "Any free crawler" },
                  ...fleet.map((c) => ({
                    value: String(c.account_id),
                    label: `${crawlerName(c)}: ${c.invites_used}/${c.invite_cap} invites`
                      + (c.worker_running ? "" : ", stopped"),
                  })),
                ]}
              />
              <Button
                className="h-control-sm px-2.5"
                disabled={busy === row.raw}
                onClick={() => onRetry(row.raw, runOn[row.raw] ? Number(runOn[row.raw]) : null)}
              >
                Retry
              </Button>
            </>
          )}
          {row.channel_id && (
            <Link
              className="text-sm text-accent-link underline"
              to={`/investigation?channel=${row.channel_id}`}
            >
              case file
            </Link>
          )}
          {/* A dead letter is a result they never got; a delivered one may simply be older
              than the crawl. Both are re-sent by the same button and the same dispatcher, so
              only the wording differs -- "send again" is a failure being fixed, "resend" is a
              newer document going out on purpose. */}
          {(row.delivery === "dead" || row.delivery === "delivered") && (
            <Button
              className="h-control-sm px-2.5"
              disabled={busy === row.raw}
              onClick={() => onResend(row.raw)}
              title={row.delivery === "dead"
                ? "This result never reached them. Queue it again."
                : "Send the case file again, rendered from what the crawl holds now."}
            >
              {row.delivery === "dead" ? "Send again" : "Resend"}
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <Table
      columns={columns}
      rows={targets}
      rowKey={(row) => row.raw}
      maxHeight={520}
      empty={<EmptyState kind="crawl" title="This complaint names no channels."
                         detail="Every target it was filed with was recorded; none is listed here." />}
    />
  );
}
