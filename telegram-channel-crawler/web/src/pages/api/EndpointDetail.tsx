/**
 * One endpoint in full: what it takes, who may call it, and a request that runs.
 *
 * The guard is stated first because it is the thing the generated OpenAPI cannot say and the
 * thing an integrator hits first: an endpoint a sister project may not call is not a matter of
 * getting the body right, and reading that in a 403 at the end of a day's work is the failure
 * this panel exists to prevent.
 */
import type { ApiReference, OpenApiOperation } from "@/lib/api";
import {
  Card,
  CardHeader,
  CopyButton,
  EmptyState,
  MethodBadge,
  Mono,
  Table,
  type Column,
} from "@/components";
import { bodyMedia, bodyOf, paramsOf, type Field } from "./schema";
import { Markdown } from "./Markdown";
import { curlFor } from "./curl";

const FIELDS: Column<Field>[] = [
  {
    key: "name",
    header: "Field",
    render: (f) => (
      <span>
        <Mono>{f.name}</Mono>
        {f.required ? <span className="ml-1 text-risk-high-text">*</span> : null}
      </span>
    ),
  },
  { key: "type", header: "Type", render: (f) => <Mono className="text-ink-muted">{f.type}</Mono> },
  { key: "where", header: "In", render: (f) => <span className="text-ink-faint">{f.where}</span> },
  {
    key: "note",
    header: "Notes",
    render: (f) => <span className="text-ink-muted">{f.note || "—"}</span>,
  },
];

function Guard({ roles, permission }: { roles: string[]; permission: string | null }) {
  const withheld = permission !== null && !roles.includes("service");
  return (
    <div className="space-y-1 text-base">
      <div>
        <span className="text-ink-faint">Requires </span>
        {permission ? (
          <Mono className="text-ink-head">{permission}</Mono>
        ) : (
          <span className="text-ink-body">any valid credential</span>
        )}
      </div>
      <div className="text-ink-muted">
        Callable by {roles.length ? roles.join(", ") : "nobody"}
        {withheld ? (
          <span className="text-risk-med-text">, withheld from a sister project's token</span>
        ) : null}
      </div>
    </div>
  );
}

export function EndpointDetail({ method, path, op, doc }: {
  method: string;
  path: string;
  op: OpenApiOperation;
  doc: ApiReference;
}) {
  const guard = doc.guards[`${method} ${path}`] ?? { permission: null, roles: [] };
  const params = paramsOf(op, doc.openapi);
  const body = bodyOf(op, doc.openapi);
  const media = bodyMedia(op);
  const example = curlFor(method, path, op, doc.openapi, window.location.origin);

  return (
    <div className="space-y-3">
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-2">
          <MethodBadge method={method} />
          <Mono className="text-md text-ink-head">{path}</Mono>
          <CopyButton text={path} label="Copy path" />
        </div>
        {op.summary ? <p className="mt-2 text-base text-ink-body">{op.summary}</p> : null}
        {op.description && op.description !== op.summary ? (
          <p className="mt-2 whitespace-pre-line text-base text-ink-muted">
            <Markdown text={op.description} />
          </p>
        ) : null}
        <div className="mt-3 border-t border-surface-line pt-3">
          <Guard roles={guard.roles} permission={guard.permission} />
        </div>
      </Card>

      <Card>
        <CardHeader title="Parameters" action={params.length ? <span className="text-sm text-ink-faint">* required</span> : null} />
        <div className="p-3">
          <Table
            rows={params}
            columns={FIELDS}
            rowKey={(f) => `${f.where}:${f.name}`}
            maxHeight={260}
            empty={
              <EmptyState
                kind="query"
                title="No parameters"
                detail="This endpoint takes nothing in the path or the query string."
              />
            }
          />
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Request body"
          action={media ? <Mono className="text-ink-faint">{media}</Mono> : null}
        />
        <div className="p-3">
          <Table
            rows={body}
            columns={FIELDS}
            rowKey={(f) => f.name}
            maxHeight={260}
            empty={
              <EmptyState
                kind="query"
                title="No body"
                detail={
                  media
                    ? `Sent as ${media}, with no named fields.`
                    : "This endpoint takes no request body."
                }
              />
            }
          />
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Example request"
          action={<CopyButton text={example} label="Copy request" />}
        />
        <div className="p-3">
          <pre className="overflow-x-auto rounded bg-surface-page p-3 font-mono text-xs text-ink-body">
            {example}
          </pre>
          <p className="mt-2 text-sm text-ink-faint">
            Built from this endpoint's own schema rather than written by hand, so it cannot
            describe a field the endpoint has stopped taking.
          </p>
        </div>
      </Card>
    </div>
  );
}
