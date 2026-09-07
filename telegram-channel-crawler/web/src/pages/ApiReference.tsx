/**
 * The API's own documentation, for the sister projects that will call it.
 *
 * Read from `/api/reference` on every load rather than written here. FastAPI already derives
 * the paths, parameters and bodies from the code that serves them, so a page that restated
 * them would be a second copy going stale from the day it was written — and a caller cannot
 * tell a stale document from a correct one until the request fails.
 *
 * What the generated document cannot carry is who may call an endpoint: authorization lives
 * inside the use case, so every route looks alike in the schema. The API derives that too and
 * sends it alongside, which is the column this page exists for.
 */
import { useEffect, useMemo, useState } from "react";
import { reference as referenceApi, type ApiReference as Doc, type OpenApiOperation } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  Banner,
  Card,
  CardHeader,
  Checkbox,
  Field,
  ListRow,
  Loading,
  MethodBadge,
  Mono,
  PageHeader,
  ScrollArea,
  Select,
} from "@/components";
import { EndpointDetail } from "./api/EndpointDetail";

interface Endpoint {
  method: string;
  path: string;
  op: OpenApiOperation;
  tag: string;
  permission: string | null;
  roles: string[];
}

/**
 * Every operation, in the order the schema lists them.
 *
 * The order is the API's own: `app.py` mounts its routers deliberately and says that the mount
 * order is what sets the order of the generated document. A list of tag names kept here would
 * be a second opinion about that, and a wrong one the first time a router is renamed. The
 * first draft did exactly that, guessed the module names rather than the tags, and every
 * unrecognised group silently sorted to the top.
 */
function flatten(doc: Doc): Endpoint[] {
  const out: Endpoint[] = [];
  for (const [path, item] of Object.entries(doc.openapi.paths)) {
    for (const [method, op] of Object.entries(item)) {
      const guard = doc.guards[`${method.toUpperCase()} ${path}`];
      out.push({
        method: method.toUpperCase(),
        path,
        op,
        tag: op.tags?.[0] ?? "other",
        permission: guard?.permission ?? null,
        roles: guard?.roles ?? [],
      });
    }
  }
  return out;
}

/** The groups present, in first-appearance order. */
function groupsOf(endpoints: Endpoint[]): string[] {
  return [...new Set(endpoints.map((e) => e.tag))];
}

const AUDIENCES = [
  { value: "", label: "Everything" },
  { value: "service", label: "A sister project may call it" },
  { value: "open", label: "No permission needed" },
  { value: "mine", label: "I may call it" },
];

export function ApiReference() {
  const { principal } = useAuth();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [audience, setAudience] = useState("");
  const [writesOnly, setWritesOnly] = useState(false);
  const [chosen, setChosen] = useState("");

  useEffect(() => {
    referenceApi
      .get()
      .then(setDoc)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load the reference."));
  }, []);

  const endpoints = useMemo(() => (doc ? flatten(doc) : []), [doc]);

  const mine = useMemo(
    () => new Set(principal?.allowed_actions ?? []),
    [principal],
  );

  const shown = useMemo(() => {
    const term = query.trim().toLowerCase();
    return endpoints.filter((e) => {
      if (term && !`${e.method} ${e.path} ${e.op.summary ?? ""} ${e.permission ?? ""}`
        .toLowerCase().includes(term)) return false;
      if (writesOnly && e.method === "GET") return false;
      if (audience === "service" && !e.roles.includes("service")) return false;
      if (audience === "open" && e.permission !== null) return false;
      if (audience === "mine" && e.permission !== null && !mine.has(e.permission)) return false;
      return true;
    });
  }, [endpoints, query, audience, writesOnly, mine]);

  const selected = shown.find((e) => `${e.method} ${e.path}` === chosen) ?? shown[0] ?? null;

  if (error) return <Banner tone="error">{error}</Banner>;
  if (!doc) return <Loading label="Reading the API reference" />;

  const groups = groupsOf(shown);

  return (
    <div className="space-y-4">
      <PageHeader
        title="API reference"
        subtitle={`${endpoints.length} endpoints, generated from the running code on every load.`}
      />

      <Card>
        <CardHeader
          title="Calling this API from another project"
          action={<Mono className="text-ink-faint">{doc.openapi.info.version}</Mono>}
        />
        <div className="grid gap-4 p-4 text-base md:grid-cols-3">
          <div>
            <div className="text-sm font-semibold uppercase tracking-wide text-ink-faint">
              Credential
            </div>
            <p className="mt-1 text-ink-muted">
              A sister project sends a <Mono>tgc_</Mono> bearer token on every request:{" "}
              <Mono className="text-ink-body">Authorization: Bearer …</Mono>. An administrator
              issues one on the Analysts screen. The console itself sends no header; it holds
              an <Mono>HttpOnly</Mono> session cookie instead.
            </p>
          </div>
          <div>
            <div className="text-sm font-semibold uppercase tracking-wide text-ink-faint">
              What a token may do
            </div>
            <p className="mt-1 text-ink-muted">
              A service token is deliberately narrower than an analyst. It reads the corpus and
              may ask whether a channel is still up; it may not queue a crawl, file a report, or
              write anything. Each endpoint below states its own answer.
            </p>
          </div>
          <div>
            <div className="text-sm font-semibold uppercase tracking-wide text-ink-faint">
              Pacing
            </div>
            <p className="mt-1 text-ink-muted">
              {doc.limits.rechecks_per_hour} liveness rechecks per caller per hour, because each
              one spends a resolve from the budget that caps the whole crawl. Sign-ins are
              limited to {doc.limits.logins_per_window} per{" "}
              {Math.round(doc.limits.login_window_seconds / 60)} minutes per address. Over either,
              the API answers 429 with <Mono>Retry-After</Mono>.
            </p>
          </div>
        </div>
      </Card>

      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-64 flex-1">
          <Field
            label="Find an endpoint"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="path, summary or permission"
          />
        </div>
        <Select
          label="Who may call it"
          value={audience}
          onChange={(e) => setAudience(e.target.value)}
          options={AUDIENCES}
        />
        <Checkbox
          checked={writesOnly}
          onChange={(e) => setWritesOnly(e.target.checked)}
          label="Writes only"
          hint="Everything that is not a GET."
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
        <Card>
          <CardHeader
            title="Endpoints"
            action={<span className="text-sm text-ink-faint">{shown.length} shown</span>}
          />
          <ScrollArea height={640} className="p-2">
            {groups.map((tag) => (
              <div key={tag} className="mb-3">
                <div className="px-2 py-1 text-sm font-semibold uppercase tracking-wide text-ink-faint">
                  {tag}
                </div>
                {shown
                  .filter((e) => e.tag === tag)
                  .map((e) => {
                    const key = `${e.method} ${e.path}`;
                    const active = selected && key === `${selected.method} ${selected.path}`;
                    return (
                      <ListRow key={key} selected={Boolean(active)} onSelect={() => setChosen(key)}>
                        <MethodBadge method={e.method} />
                        <Mono className="truncate text-ink-body">
                          {e.path.replace(/^\/api/, "")}
                        </Mono>
                      </ListRow>
                    );
                  })}
              </div>
            ))}
          </ScrollArea>
        </Card>

        {selected ? (
          <EndpointDetail
            key={`${selected.method} ${selected.path}`}
            method={selected.method}
            path={selected.path}
            op={selected.op}
            doc={doc}
          />
        ) : (
          <Card className="p-6">
            <Banner tone="notice">No endpoint matches that filter.</Banner>
          </Card>
        )}
      </div>
    </div>
  );
}
