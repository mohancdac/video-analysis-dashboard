# Clean Architecture completion roadmap

Written 2026-08-25. This is a roadmap for the parts of the system that are not yet fully
layered. It is not a request for a rewrite.

The project already has a useful Clean Architecture core:

- `crawler.domain` has no framework or database dependency.
- `crawler.application` receives collaborators and does not open connections.
- `crawler.adapters` isolates Postgres, Telethon, file storage, and renderers.
- `crawler.presentation` contains the Streamlit, HTTP, and CLI delivery mechanisms.
- `.importlinter` enforces these boundaries. It currently keeps six contracts.

The remaining work is at the edges and in legacy execution paths. The rule is unchanged:
move one behaviour when a feature or defect requires changing that behaviour. Preserve its
observable result first. Do not split files merely to make the tree look cleaner.

## 1. What "complete" means here

Complete does not mean that every module has a small line count, or that every database query
has a class of its own. It means that:

1. Business decisions have one home in `domain` or `application`.
2. The worker, UI, HTTP handlers, scripts, database, and Telegram API are replaceable delivery
   details around those decisions.
3. A use case can be tested without Postgres, Telethon, Streamlit, or process globals.
4. Each externally visible operation has one implementation, rather than a Streamlit path and
   an HTTP path that can drift.
5. A migration preserves crawl decisions, queue mutations, evidence, and audit records. Tests
   and differentials prove this.

It does **not** require removing all direct framework imports from `presentation`, or all
`db_pg` calls from `adapters`: both are outer layers. The concern is whether the dependency is
contained and whether an operation has a clear owner.

## 2. Current boundary map

```text
Streamlit / FastAPI / CLI / scripts / worker
                 |
        presentation and adapters
                 |
            application use cases
                 |
      domain policy, extraction, entities
```

The core arrows are enforced. The incomplete portions are the old Postgres module and worker,
large Streamlit page modules, and delivery paths that do not yet share the API/client boundary.

| Area | Current state | Architecture status | Priority |
|---|---|---|---|
| `db_pg.py` | Large legacy Postgres authority; focused adapters delegate to it | Contained, but not fully modular | Change-driven |
| `worker.py` | Crawl loop holds several concerns in one execution path | Main unfinished core boundary | High when worker changes |
| Streamlit views | Three pages still combine many UI concerns | Presentation-only debt | Change-driven |
| Streamlit operational imports | Views call config and process/account helpers | Outer-layer coupling, but poorly isolated | Medium |
| Sister-project API | Read API and auth exist; many write/use-case/file surfaces are not exposed | Delivery boundary incomplete | Product-driven |
| View client seam | A proven local/HTTP façade exists, but not every page uses it | Transition incomplete | Medium |
| `run` argument | Still threaded although only `default` exists | Intentional migration scar, not a boundary leak | Low |

## 3. Debt register and implementation guidance

### 3.1 Legacy Postgres authority: `db_pg.py`

**Current state.** `db_pg.py` is still the authority for code not yet moved. Several focused
Postgres adapters intentionally delegate to it. The project has a ratchet in
`tests/test_db_pg_surface.py`: public functions that lose their final caller must be deleted,
wired, or explicitly marked as unreferenced.

**Why this is incomplete.** One module owns unrelated query families and still contains some
queue and crawl decisions. It makes the eventual owner of a behaviour less obvious and makes a
focused change harder to test in isolation.

**What not to do.** Do not copy SQL and policy out of `db_pg.py` into a new repository while
leaving the original live. That creates two definitions of task priority, deduplication, and
frontier decisions. A duplicated rule is worse than a delegated legacy call.

**Target.** Each aggregate has one adapter module with a narrow public vocabulary. Existing
examples include `channels.py`, `tasks.py`, `investigation.py`, `seeds.py`, and the `intel/`,
`registry/`, `media/`, and `crawl/` packages. The use case sees only the operations it needs;
the adapter owns the SQL and any temporary delegation.

**When changing a legacy behaviour:**

1. Name the behaviour and its observable contract: inputs, rows changed, queue priority,
   exception/result shape, and audit event.
2. Put the decision in a domain policy or application use case if it is a decision. Keep a
   query, transaction, and Postgres-specific concurrency mechanism in the adapter.
3. Add or extend a focused repository. It may call the old `db_pg` function at first.
4. Move one caller to the repository through a composition root (`deps.py`, worker assembly,
   or a script entry point). Do not give the use case a connection.
5. Run old and new against representative inputs in a rolled-back transaction and compare
   result values and the affected rows. For a queue operation, compare task kind, status,
   origin, params, and priority—not only whether a row exists.
6. Switch the remaining callers only after the differential is stable. Then remove the old
   function or make it a thin compatibility wrapper until no caller remains.
7. Update `test_db_pg_surface.py`; its exception list must shrink or remain justified.

**Good first slices.** Move a slice only when its caller changes. Prefer an existing aggregate
boundary, such as a new task operation in `tasks.py`, a channel read model in `channels.py`, or
a seed action in `crawl/seeds.py`. Leave the currently deliberate delegations alone until their
owning repository must gain new behaviour.

**Done when.** No use case imports `db_pg` (already enforced), no new code adds a direct
legacy dependency without an adapter owner, and each retired `db_pg` operation has a repository
contract plus a behaviour-preservation test.

### 3.2 Crawl worker: `worker.py`

**Current state.** The worker remains a legacy root-level executable. In particular,
`fetch_history` coordinates claiming work, Telethon reads, message persistence, extraction,
media/OCR handoff, scoring, progress, retries, and task completion. The domain already has
`RawMessage`, `MessageSource`, media policy, fetch-window policy, and crawl error vocabulary.

**Why this is incomplete.** The crawl's most consequential path mixes orchestration,
infrastructure, and several policies. A new pipeline stage risks becoming another inline branch
inside the loop.

**Target.** Keep `worker.py` as an executable adapter, but make it assemble a small application
orchestration service. The orchestration service receives ports for task claiming, message
source, persistence, media storage/queue, clock, and progress reporting. It invokes pure
functions for extraction, classification inputs, and policy decisions.

**Safe extraction sequence:**

1. Do not extract the whole worker. Select one stable seam, for example message processing,
   media handling, task disposition, or progress reporting.
2. Define input and output values before interfaces. For example, a message-processing function
   takes a `RawMessage`, fetch context, and policy settings, then returns extracted evidence and
   requested persistence actions. It does not call Telethon or Postgres.
3. Introduce a narrow protocol only where there are two meaningful implementations or a costly
   dependency to fake. `MessageSource` is the model. Do not create a protocol for every query.
4. Keep the old loop as the adapter that translates its current objects into the new values and
   executes the returned actions.
5. Test the extracted function with hand-built values. Add an integration test that records the
   old and new database action sequence for the same task in a rolled-back transaction.
6. Move the next concern only after the first one has a stable contract. Preserve the existing
   error translation: unknown crawl failures remain retryable.

**First candidate.** A new OCR or classifier stage should be a function over `RawMessage` and
stored evidence, as the project guide already requires. It must not add a seventh independent
concern to `fetch_history`.

**Done when.** `worker.py` is primarily process startup, account/session setup, dependency
assembly, and a small task loop. Each pipeline stage has a named owner, a focused test suite,
and no direct knowledge of a Telethon exception outside the Telegram adapter.

### 3.3 Large Streamlit views

**Current state.** `views/investigation.py`, `views/dashboard.py`, and
`views/control_center.py` are large presentation modules. The import contract correctly stops
them from opening Postgres connections; they obtain repositories through `deps.py` and call use
cases. They still combine page layout, widget state, formatting, action feedback, export setup,
and some operational wiring.

**Why this is incomplete.** It violates the practical single-responsibility rule: a change to
one tab or panel makes a large page costly to read and easy to disturb. It does not violate the
inward dependency rule, so it must not receive the same urgency as a core leak.

**Target.** A view module becomes a thin page coordinator. It imports page-specific rendering
components, gets data through a client/read model or `deps.py`, invokes one use case per action,
and owns only page-level navigation state.

**How to split a view:**

1. Split by a user-visible capability, not by technical type. For example, Investigation can
   separate verdict, websites, attachments, messages, and network panels; Control Center can
   separate workers/accounts, queue, seeds, and tuning.
2. Move pure formatting, table construction, and conversion into presentation helpers with no
   `st.*` calls. Unit-test these as ordinary functions when their output is consequential.
3. Put a widget group and the action it triggers in the same component. The component calls a
   passed-in action; it does not import an adapter or open a connection.
4. Keep session state keys in `context.py` or a page-state helper. Document key ownership to
   avoid a split component silently resetting another component's selection.
5. Preserve output with screenshot/manual acceptance checks and existing page tests. For a CSV,
   PDF, DOCX, or JSON export, compare bytes or parsed content, not just button presence.
6. Keep the import-linter view rule green. A new component may not import `psycopg2`, `db_pg`,
   or a persistence adapter.

**Done when.** Each page entry point reads as page composition and each high-change panel lives
in its own module. Do not set a line-count target; move when a capability changes.

### 3.4 Operational presentation dependencies

**Current state.** Some Streamlit modules import `config`, `process_manager`,
`account_manager`, or `rescore_channels` directly. This is permitted because presentation is
an outer layer, but it ties UI code to mutable configuration and process details.

**Target.** Treat runtime configuration, worker process control, and account administration as
adapter capabilities. Presentation calls application use cases such as `crawl_settings`,
`worker_control`, and `telegram_accounts`; composition roots supply the concrete adapters.

**Implementation path:**

1. When changing a control-center capability, add the required operation to the existing use
   case or a new focused one. Validate and authorise it there.
2. Put file/process/config mechanics behind an adapter with an explicit result value. The
   adapter may initially delegate to the old module.
3. Have the view call the use case via `deps.py`; it should render a returned status, not infer
   success from a process-global or imported setting.
4. Test refusal before the adapter is called and test adapter results separately from widget
   code.

**Done when.** A page has no reason to know how a worker is started, where a runtime override
is stored, or how account credentials are persisted.

### 3.5 HTTP API and the local/HTTP client seam

**Current state.** The API has analyst/session authentication and a substantial read surface.
`presentation/client` proves that local and HTTP paths can have the same result, but only part
of the console uses it. Many write operations, downloads, and upload-based searches remain
Streamlit-only.

**Why this is incomplete.** Clean Architecture benefits only if another delivery mechanism can
invoke the same use cases. A second path must not recreate Streamlit business logic in routes.

**Target.** FastAPI routes remain transport-only: parse request, acquire dependencies, call one
use case, translate a result/error. `application` remains the sole home for permission checks,
validation decisions, audit events, and queue semantics. `client/base.py` is the delivery
contract for views during the transition.

**Recommended order:**

1. Add write routes in the order in `docs/web-frontend-plan.md`: investigation actions, queue
   actions, seed/launch, reports, then operational and administration work.
2. Add file download routes and multipart upload routes with explicit byte limits and
   server-side type detection.
3. Add task-progress polling before SSE. Use existing task progress fields and database time.
4. For each route, add an HTTP client operation and parity coverage against the local client.
5. Flip one Streamlit page to the client seam while its local implementation still exists.
   Compare output and permission results before replacing the UI.

**Route acceptance checklist:**

- The route has no business decision beyond transport parsing and response mapping.
- The use case calls `require()` before validation or repository access.
- Service and analyst permissions are both tested where relevant.
- Refusal does not call the repository.
- The audit actor and result are identical over local and HTTP paths.
- Large results page; downloads have correct content type; uploads have a size limit.

### 3.6 Repository ports and value types: introduce only when useful

**Current state.** The domain has meaningful ports for Telegram and media because those hide
costly, volatile infrastructure. Most application repositories are injected as Python objects
with implicit method contracts.

**Assessment.** This is not a defect by itself. A protocol per repository would add names
without creating a second implementation or a useful test seam.

**Rule for future work.** Add a `Protocol` at the application/domain boundary only when at
least one is true:

- there are two real implementations, such as local and remote;
- the dependency is expensive, rate-limited, or non-deterministic and a fake makes unit tests
  materially better;
- a use case needs a stable contract shared by more than one caller;
- a migration would otherwise leak a concrete adapter type inward.

Keep query-result dictionaries at an adapter/read-model boundary only when they are truly
read-model shaped. Promote a value to a frozen entity or dataclass when domain policy relies on
its invariants, when several callers construct it, or when a field-name mistake could change a
decision. Do not turn every SQL row into an entity.

### 3.7 The pinned `run` parameter

**Current state.** The dataset is now only `default`, but `run` remains threaded through use
cases and repositories. The API correctly does not publish it.

**Assessment.** This is deliberate compatibility scaffolding, not a Clean Architecture breach.
Removing it is broad mechanical churn with little current user value.

**Future action.** Remove it only as a separately funded, behaviour-preserving cleanup after
the worker and API no longer need compatibility with old call signatures. First add a
mechanical codemod or an AST check, migrate callers in one short-lived branch, and verify every
database target still resolves to `public`. Do not mix this with a feature change.

## 4. Recommended sequence

Use this order when real work creates a choice. Stop after any stage; each produces a useful,
safe boundary on its own.

1. **Protect the core continuously.** Run `lint-imports` and focused tests on every change.
   Add a contract before a new boundary becomes widely used.
2. **Extract a worker pipeline seam when worker behaviour changes.** This has the highest
   architectural leverage because it touches crawl cost, evidence, and error disposition.
3. **Move the matching Postgres slice behind its existing aggregate adapter.** Delegate first;
   replace legacy SQL only after a differential proves equivalence.
4. **Expose the same use case through the API and client seam if another UI or team needs it.**
   This makes the delivery mechanism replaceable without duplicating rules.
5. **Split only the affected Streamlit panel.** Keep presentation changes at the edge and use
   the API/client parity path to reduce replacement risk.
6. **Retire legacy code after its last caller leaves.** Remove dead functions and update the
   surface ratchet immediately. A compatibility wrapper is temporary, not a second owner.

## 5. Definition of done for any extraction

An architecture change is complete only when all of these are true:

1. The new owner and boundary are named in code and, if non-obvious, documented in its package
   README.
2. Dependency direction remains valid; `lint-imports` is green.
3. The use case has no connection/process/framework import and takes collaborators explicitly.
4. Authentication, authorisation, validation, audit, and error disposition remain in their
   existing correct layer.
5. Tests cover the decision without live infrastructure where possible.
6. A differential or rolled-back integration test proves preservation for database/queue/crawl
   changes.
7. No duplicate implementation remains live. The old path is deleted, delegated, or explicitly
   kept as a compatibility boundary with one owner.
8. Operational documentation and deployment commands match the new entry point.

## 6. Things to avoid

- Do not create a generic "repository" abstraction that hides useful domain names.
- Do not move business rules into SQL, Streamlit callbacks, FastAPI handlers, or worker error
  handlers because that is convenient at a call site.
- Do not split a module and copy helpers into both halves.
- Do not replace all legacy adapters in one migration without a feature driver and a
  behaviour-preservation differential.
- Do not add a remote API route that calls `db_pg` directly when an application use case exists.
- Do not treat a green import graph as proof that a page is cohesive; the graph protects
  direction, while focused modules protect comprehension.

The architecture is already a sound foundation. This roadmap keeps it that way while the
legacy edges become smaller through ordinary product work.
