/**
 * The one way this app talks to the API.
 *
 * Every call is same-origin — Vite proxies /api in development, nginx serves both from one
 * host in production — so the session cookie, which is SameSite=Strict, is actually sent.
 * Nothing here reads or writes that cookie: it is HttpOnly and the browser attaches it.
 */

/** A refusal the API stated. `reason` is present where the API offers a machine-readable one. */
export class ApiError extends Error {
  readonly status: number;
  readonly reason?: string;
  readonly body: Record<string, unknown>;

  constructor(status: number, body: Record<string, unknown>) {
    // The API writes `detail` for a person to read; prefer it over anything invented here.
    const detail = typeof body.detail === "string" ? body.detail : "";
    super(detail || `The request failed (${status}).`);
    this.name = "ApiError";
    this.status = status;
    this.reason = typeof body.reason === "string" ? body.reason : undefined;
    this.body = body;
  }
}

/** Raised when the API could not be reached at all — a different problem from a refusal. */
export class NetworkError extends Error {
  constructor() {
    super("The console could not reach the server. Check that the API is running.");
    this.name = "NetworkError";
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      // Same-origin rather than "include": the cookie is same-site by design, and "include"
      // would only matter for a cross-origin setup this app must never have.
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new NetworkError();
  }

  if (response.status === 204) return undefined as T;

  let body: Record<string, unknown> = {};
  try {
    body = (await response.json()) as Record<string, unknown>;
  } catch {
    if (response.ok) return undefined as T;
  }
  if (!response.ok) throw new ApiError(response.status, body);
  return body as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

// ------------------------------------------------------------------ what /api/auth returns

/** Who the caller is, and what they may do. */
export interface Principal {
  kind: "analyst" | "service";
  username: string;
  analyst_id: number | null;
  display_name: string;
  role: string;
  is_active: boolean;
  /**
   * A courtesy for deciding what to draw, exactly as `nav.specs_for` is in the console.
   * NOT the enforcement point — `require()` inside each use case is, and every screen must
   * still handle a 403 it did not expect.
   */
  allowed_actions: string[];
}

export interface SignedIn extends Principal {
  token: string;
  expires_at: string;
  idle_seconds: number;
}

export const auth = {
  me: () => api.get<Principal>("/api/auth/me"),
  signIn: (username: string, password: string) =>
    api.post<SignedIn>("/api/auth/login", { username, password }),
  signOut: () => api.post<{ ended: number }>("/api/auth/logout"),
  changePassword: (username: string, current_password: string, new_password: string) =>
    api.post<{ changed: boolean; sessions_ended: number }>("/api/auth/password", {
      username,
      current_password,
      new_password,
    }),
};

// ------------------------------------------------------------------------------ seeds

export interface Seed {
  identifier: string;
  kind: string | null;
  status: string | null;
  channel_id: number | null;
  first_added_by: string | null;
  first_added_at: string | null;
  last_added_at: string | null;
  times_submitted: number;
  campaigns: string[];
  note: string | null;
  /** Named for what it usually is: a bot handle or an already-held channel is not an error. */
  why: string | null;
}

export interface SeedListing {
  /** `{status: n}` plus `total`. Travels with the rows so an empty list can say WHICH empty. */
  counts: Record<string, number>;
  count: number;
  seeds: Seed[];
}

export const seeds = {
  list: (params: { status?: string; q?: string } = {}) => {
    const query = new URLSearchParams();
    if (params.status) query.set("status", params.status);
    if (params.q) query.set("q", params.q);
    const suffix = query.toString();
    return api.get<SeedListing>(`/api/seeds${suffix ? `?${suffix}` : ""}`);
  },
  add: (seed: string, note?: string) =>
    api.post<{ queued: boolean; message: string }>("/api/seeds", { seed, note: note ?? "" }),
};

// --------------------------------------------------------------------------- analysts

export interface Analyst {
  analyst_id: number;
  username: string;
  display_name: string | null;
  email: string | null;
  role: string;
  is_active: boolean;
  must_change_password: boolean;
  failed_attempts: number;
  locked_until: string | null;
  created_at: string | null;
  created_by: string | null;
  last_login_at: string | null;
}

export const analysts = {
  list: () => api.get<{ analysts: Analyst[] }>("/api/analysts"),
  create: (username: string, role: string, display_name?: string, email?: string) =>
    api.post<{ analyst_id: number; temporary_password: string }>("/api/analysts", {
      username,
      role,
      display_name: display_name ?? "",
      email: email ?? "",
    }),
  resetPassword: (id: number) =>
    api.post<{ temporary_password: string }>(`/api/analysts/${id}/password-reset`),
  setActive: (id: number, is_active: boolean) =>
    api.post<{ sessions_ended: number }>(`/api/analysts/${id}/active`, { is_active }),
  setRole: (id: number, role: string) => api.post<unknown>(`/api/analysts/${id}/role`, { role }),
  unlock: (id: number) => api.post<unknown>(`/api/analysts/${id}/unlock`),
  revokeSessions: (id: number) =>
    api.post<{ sessions_ended: number }>(`/api/analysts/${id}/sessions/revoke`),
};

// --------------------------------------------------------------------- reverse lookup

/** One matched selector, and the channels behind it. */
/**
 * A credential a sister project calls the API with.
 *
 * Never carries `token_hash`, and the token itself exists exactly once — in the response to
 * the call that issued it. A revoked credential stays in the listing: one that vanished when
 * it was turned off could not be reviewed afterwards.
 */
export interface ServiceCredential {
  service_id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  created_at: string | null;
  created_by: string;
  expires_at: string | null;
  revoked_at: string | null;
  revoked_by: string | null;
  revoked_why: string | null;
  last_seen_at: string | null;
}

export const services = {
  list: () => api.get<{ services: ServiceCredential[] }>("/api/services"),
  issue: (name: string, description: string, lifetime_days: number) =>
    api.post<{ name: string; token: string; expires_at: string | null; note: string }>(
      "/api/services", { name, description, lifetime_days }),
  revoke: (name: string, reason: string) =>
    api.post<{ name: string; revoked: boolean; note: string }>(
      `/api/services/${encodeURIComponent(name)}/revoke`, { reason }),
};

export interface SearchRow {
  value: string;
  kind: string;
  mentions: number;
  channels: number;
  /** exact > subdomain > contains > message_text. Part of the finding, not decoration. */
  tier: string | null;
  first_at: string | null;
  last_at: string | null;
  /** Capped. `channels_total` is the true count — showing twelve and calling it twelve lies. */
  promoting: SearchChannel[];
  channels_total: number;
}

/**
 * Liveness, as `channel_to_json` serves it.
 *
 * Deliberately typed, because the flat and nested spellings of this have already been
 * confused once: `status` is THIS on the roster endpoints and the crawl-status STRING on the
 * raw search rows. Reading `.toUpperCase()` off it blanked the Dashboard.
 */
export interface ChannelStatus {
  state: string | null;
  label: string | null;
  checked_at: string | null;
  checked_by: string | null;
  stale: boolean;
  ban: { category: string; jurisdiction: string | null; label: string } | null;
}

export interface SearchChannel {
  channel_id: number;
  title: string | null;
  username: string | null;
  tme_link: string | null;
  risk_score: number | null;
  classifier_result: string | null;
  risk_source: string | null;
  risk_set_by: string | null;
  status_state?: string | null;
  status_checked_at?: string | null;
  status_checked_by?: string | null;
  /** The nested form. A string here means the row came from the raw search path. */
  status?: ChannelStatus | string | null;
  member_count: number | null;
  mentions?: number;
  targets_india?: boolean;
}

/** One kind's answer. `total` is what matched before the cap; `corpus` is how many exist. */
export interface SearchSection {
  kind: string;
  rows: SearchRow[];
  total: number;
  corpus: number;
  /** False when an opt-in section was not requested — distinct from requested-and-empty. */
  searched: boolean;
  note: string;
}

export interface SearchResult {
  raw: string;
  sections: SearchSection[];
  readings: { kind: string; value: string; why: string }[];
  channels: SearchChannel[];
  shared: { kind: string; value_norm: string; channels: number; mentions: number }[];
  notes: string[];
  searched: number;
  sweep_total: number;
  message_total: number;
  searched_message_text: boolean;
  /** Present on a hash lookup: what was hashed, and the limitation of matching exact bytes. */
  sha256?: string;
  bytes?: number;
  note?: string;
}

export const search = {
  run: (q: string, opts: { subdomains?: boolean; messageText?: boolean } = {}) => {
    const query = new URLSearchParams({ q, full: "true" });
    query.set("include_subdomains", String(opts.subdomains ?? true));
    query.set("include_message_text", String(opts.messageText ?? false));
    return api.get<SearchResult>(`/api/search?${query.toString()}`);
  },
  byFile: async (kind: "image" | "apk", file: File) => {
    const form = new FormData();
    form.append("file", file);
    // No Content-Type header: the browser must set the multipart boundary itself, and one set
    // by hand is a boundary the server cannot parse.
    const response = await fetch(`/api/search/${kind}`, {
      method: "POST",
      credentials: "same-origin",
      body: form,
    });
    const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    if (!response.ok) throw new ApiError(response.status, body);
    return body as unknown as SearchResult;
  },
};

// ------------------------------------------------------------------------------ fetch

/** One crawler account: the numbers, and the rule's own verdict on them. */
export interface Crawler {
  account_id: number;
  name: string;
  session: string | null;
  is_active: boolean;
  in_flood: boolean;
  authorized: boolean;
  worker_running: boolean;
  worker_uptime: number | null;
  resolves_used: number;
  resolve_cap: number;
  invites_used: number;
  invite_cap: number;
  /** Null when the target is not a known channel — a resolve needs no access. */
  can_read: boolean | null;
  /** Empty means it can take the job. Never a reason to hide the account. */
  blockers: string[];
}

/** Where one queued task has got to, and why it is not moving. */
export interface TaskState {
  task_id: number;
  task_type: string;
  channel_id: number | null;
  target: string | null;
  status: string;
  stage: string;
  stage_label: string;
  stage_index: number | null;
  done: number | null;
  total: number | null;
  /** Null when there is no denominator. A bar filled to an invented 100% says it finished. */
  fraction: number | null;
  description: string;
  note: string | null;
  finished: boolean;
  progress_at: string | null;
  age_seconds: number | null;
  stalled: boolean;
  /** A claim older than the process holding it. Not running, and it blocks its channel. */
  orphaned: boolean;
  last_error: string | null;
  retry_count: number | null;
  assigned_to: number | string | null;
  waiting_reason: string | null;
  waiting_because: string;
  created_at: string | null;
  started_at: string | null;
}

export interface WaitingTask extends TaskState {
  requested_by: string | null;
  pinned_to: string | null;
  pinned_label: string | null;
  stop_requested: boolean;
  launch_id: string | null;
  /** Account ids that could run it, or null when the question does not apply. */
  can_be_run_by: number[] | null;
}

export interface PressureRow {
  account_id: string | null;
  label: string | null;
  pending: number;
  running: number;
  pending_human: number;
  waiting_since: string | null;
  waiting_seconds: number | null;
  requesters: string[];
}

/** What launching this target would cost, before anything is spent. */
export interface Preflight {
  target: string;
  parsed: boolean;
  problem?: string;
  identifier?: string;
  kind?: string | null;
  channel_id?: number | null;
  title?: string | null;
  username?: string | null;
  known?: boolean;
  needs_resolve?: boolean;
  oldest_message_id?: number | null;
  newest_message_id?: number | null;
  /** The crawl's own terminal decision. Reported, never enforced — an analyst overrules it. */
  settled?: { kind: string; why: string; firmly: boolean; first_seen: string | null } | null;
  crawlers?: Crawler[];
}

export interface FetchOptions {
  media: { value: string; label: string }[];
  content: { value: string; label: string }[];
  search_max: number;
  max_messages: number;
  max_message_id: number;
  presets: number[];
  /** In order. The rail is drawn from this, never from a list invented here. */
  stages: { value: string; label: string }[];
}

/** Every field optional. Omitting all of them is the ordinary newest-first pass. */
export interface FetchWindow {
  limit?: number | null;
  /** Separate from `limit` on purpose: a missing number must never mean "the whole history". */
  everything?: boolean;
  oldest_first?: boolean;
  before_date?: string | null;
  stop_date?: string | null;
  search?: string;
  media?: string;
  content?: string;
  download_media?: boolean;
}

export interface LaunchResult {
  launch_id: string;
  kind: string;
  task_id: number;
  identifier: string;
  channel_id: number | null;
  account_id: number | null;
  account_label: string | null;
  /** False when a job for this channel is already in flight — follow that one instead. */
  created: boolean;
  is_new_target: boolean;
  message: string;
  window: string | null;
}

export interface LaunchChain {
  launch_id: string;
  finished: boolean;
  stalled: boolean;
  orphaned: boolean;
  tasks: TaskState[];
  poll_after_seconds: number;
}

export interface UnfinishedLaunch {
  launch_id: string;
  task_id: number;
  task_type: string;
  status: string;
  channel_id: number | null;
  target: string | null;
  window: string;
  requested_by: string | null;
  created_at: string | null;
}

export const crawl = {
  options: () => api.get<FetchOptions>("/api/fetch-options"),
  crawlers: (params: { channelId?: number | null; needsResolve?: boolean } = {}) => {
    const query = new URLSearchParams();
    if (params.channelId != null) query.set("channel_id", String(params.channelId));
    if (params.needsResolve) query.set("needs_resolve", "true");
    const suffix = query.toString();
    return api.get<{ crawlers: Crawler[] }>(`/api/crawlers${suffix ? `?${suffix}` : ""}`);
  },
  pressure: () =>
    api.get<{ pinned: PressureRow[]; pool: PressureRow | null }>("/api/queue/pressure"),
  waiting: () =>
    api.get<{ count: number; waiting: number; running: number; tasks: WaitingTask[] }>(
      "/api/queue/waiting",
    ),
  preflight: (target: string) =>
    api.get<Preflight>(`/api/targets/preflight?target=${encodeURIComponent(target)}`),
  unfinished: () => api.get<{ launches: UnfinishedLaunch[] }>("/api/launches"),
  chain: (launchId: string) => api.get<LaunchChain>(`/api/launches/${encodeURIComponent(launchId)}`),
  launch: (body: { target: string; window?: FetchWindow; account_id?: number | null }) =>
    api.post<LaunchResult>("/api/launches", body),
  cancel: (taskId: number, reason: string) =>
    api.post<unknown>(`/api/tasks/${taskId}/cancel`, { reason }),
  stop: (taskId: number, reason: string) =>
    api.post<unknown>(`/api/tasks/${taskId}/stop`, { reason }),
  release: (taskId: number, reason: string) =>
    api.post<unknown>(`/api/tasks/${taskId}/release`, { reason }),
  repoint: (taskId: number, accountId: number | null) =>
    api.post<unknown>(`/api/tasks/${taskId}/repoint`, { account_id: accountId }),
};

// -------------------------------------------------------------------------- the dashboard

/** How many channels sit in each band. `banned` overlaps the bands rather than replacing
 *  them, so these deliberately do not sum to `channels`. */
export interface Bands {
  high: number;
  medium: number;
  low: number;
  unassessed: number;
  banned: number;
}

export interface Overview {
  channels: number;
  bands: Bands;
  references: number;
  edges: number;
  targets_india: number;
}

export interface GraphNode extends SearchChannel {
  kind: "channel";
  /** high | medium | low | unassessed | banned_only. */
  band: string;
  banned: boolean;
  /** Null until the channel has been read. This, not `status`, is "have we crawled it". */
  last_crawled: string | null;
}

export interface GraphEdge {
  from_channel_id: number;
  target: number | string;
  ref_key: string | null;
  edge_type: string;
  count: number;
  first_seen: string | null;
  last_seen: string | null;
}

export interface GraphData {
  nodes: GraphNode[];
  other_nodes: { id: string; kind: string }[];
  edges: GraphEdge[];
  /** How many channels matched before the render cap. The honest half of a capped canvas. */
  total_matching: number;
  shown: number;
  edges_total: number;
  edge_kinds: string[];
}

export interface WatchlistRow {
  identifier: string;
  promoter_risk: number;
  promoted_by: string | null;
  promoters: number;
  confidence: number;
  phrase: string | null;
  target_messages: number;
  target_status: string;
  evidence: string;
}

export interface ChannelPage {
  items: SearchChannel[];
  total: number;
  limit: number;
  offset: number;
}

export interface IocRow {
  value: string;
  mentions: number;
  channels: number;
}

export const dashboard = {
  overview: () => api.get<Overview>("/api/overview"),
  /** One band's channels. The band is resolved by `risk.bucket` on the server — never by a
   *  threshold compared here, which is how a tab comes to disagree with its own label. */
  band: (band: string, params: { targetsIndia?: boolean; limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams({ band });
    if (params.targetsIndia) query.set("targets_india", "true");
    query.set("limit", String(params.limit ?? 200));
    query.set("offset", String(params.offset ?? 0));
    return api.get<ChannelPage>(`/api/overview/channels?${query.toString()}`);
  },
  watchlist: () =>
    api.get<{ count: number; empty: number; watchlist: WatchlistRow[] }>("/api/watchlist"),
  graph: (params: {
    minRisk?: number;
    q?: string;
    limit?: number;
    channelsOnly?: boolean;
    edgeTypes?: string[];
  }) => {
    const query = new URLSearchParams();
    if (params.minRisk) query.set("min_risk", String(params.minRisk));
    if (params.q) query.set("q", params.q);
    if (params.limit) query.set("limit", String(params.limit));
    query.set("channels_only", String(params.channelsOnly ?? true));
    if (params.edgeTypes) query.set("edge_types", params.edgeTypes.join(","));
    return api.get<GraphData>(`/api/graph?${query.toString()}`);
  },
  channels: (params: {
    minRisk?: number;
    classifier?: string;
    restricted?: boolean;
    targetsIndia?: boolean;
    limit?: number;
    offset?: number;
  }) => {
    const query = new URLSearchParams();
    if (params.minRisk != null) query.set("min_risk", String(params.minRisk));
    if (params.classifier) query.set("classifier", params.classifier);
    if (params.restricted) query.set("restricted", "true");
    if (params.targetsIndia) query.set("targets_india", "true");
    query.set("limit", String(params.limit ?? 100));
    query.set("offset", String(params.offset ?? 0));
    return api.get<ChannelPage>(`/api/channels?${query.toString()}`);
  },
  iocs: (kind: string, params: { q?: string; limit?: number } = {}) => {
    const query = new URLSearchParams();
    if (params.q) query.set("q", params.q);
    query.set("limit", String(params.limit ?? 100));
    return api.get<{ kind: string; items: IocRow[]; total: number }>(
      `/api/iocs/${kind}?${query.toString()}`,
    );
  },
};

// ------------------------------------------------------------------------ investigation

/** One signal the classifier scored, and the words it matched. */
export interface Reason {
  detail?: string;
  category?: string;
  severity?: string;
  points?: number;
  matched?: string[];
}

export interface ChannelDetail extends SearchChannel {
  aliases: string[];
  admins: { username?: string | null; display_name?: string | null; tg_user_id?: number;
            role?: string; also_channels?: number }[];
  bots: { username: string; mention_count?: number; also_channels?: number }[];
  description: string | null;
  classifier_reasons: Reason[];
  classifier_score: number | null;
  classifier_classification: string | null;
  language: string | null;
  /** The CRAWL's own state — DONE, RESTRICTED. Named apart from `status`, the liveness. */
  crawl_status: string | null;
  targets_india: boolean;
  india_signals: string[];
  first_seen: string | null;
  restricted: boolean;
  restriction_reason: string | null;
  last_crawled: string | null;
}

export interface WebsiteStatus {
  target: string;
  /** live | blocked | dead, or null when nobody has looked. Null is not dead. */
  verdict: string | null;
  checked_at: string | null;
  detail: string | null;
  http_status: number | null;
  final_host: string | null;
}

export interface WebsiteRow {
  value: string;
  mentions: number;
  also_channels: number;
  /** Why it is off the main list, or null. Hidden is not deleted — it still scores. */
  hidden: string | null;
  shortener: boolean;
  status: WebsiteStatus;
}

export interface ChannelWebsites {
  channel_id: number;
  domains: WebsiteRow[];
  urls: { value: string; mentions: number; status: WebsiteStatus }[];
  suppressed: string[];
}

export interface ClusterPeer {
  channel_id: number;
  title: string | null;
  username: string | null;
  risk_score: number | null;
}

export interface ClusterNode {
  channel_id: number;
  title: string | null;
  username: string | null;
  risk_score: number | null;
  band: string;
  banned: boolean;
  member_count: number | null;
  last_crawled: string | null;
}

export interface Cluster {
  channel_id: number;
  size: number;
  community: number[];
  density: number;
  /** Pairs that cite each other. Far stronger than a one-way shout-out. */
  mutual: number[][];
  peers: ClusterPeer[];
  /** The evidence behind the cluster: same operator, bot, domain, wallet or UPI ID. */
  shared: Record<string, { value: string; peers: number[] }[]>;
  /** The induced subgraph — references BETWEEN the neighbourhood, not a star from the centre. */
  edges: { from_channel_id: number; target: number; count: number }[];
  nodes: Record<string, ClusterNode>;
}

export interface Promotion {
  ref_key?: string | null;
  from_channel_id?: number | null;
  src_username?: string | null;
  src_title?: string | null;
  src_risk?: number | null;
  promo_kind: string;
  confidence: number | null;
  keyword: string | null;
  snippet: string | null;
  tgt_status?: string | null;
  to_channel_id?: number | null;
}

export interface ChannelNetwork {
  channel_id: number;
  outbound: { ref_key: string | null; edge_type: string; target_id: number | null;
              count: number; first_seen: string | null; last_seen: string | null }[];
  inbound: { from_channel_id: number; edge_type: string; count: number;
             first_seen: string | null; last_seen: string | null }[];
  nodes: Record<string, SearchChannel>;
}

export interface Message {
  message_id: number;
  date: string | null;
  text: string | null;
  has_media: boolean;
}

export interface MediaItem {
  msg_id: number;
  kind?: string;
  file_name?: string | null;
  mime_type?: string | null;
  file_size?: number | null;
  detail?: string | null;
  message_date?: string | null;
}

export interface ChannelEvidence {
  channel_id: number;
  domains: { value: string; mentions: number }[];
  urls: { value: string; mentions: number }[];
  wallets: { value: string; mentions: number }[];
  upi_ids: { value: string; mentions: number }[];
  phones: { value: string; mentions: number }[];
  emails: { value: string; mentions: number }[];
  images: { sha256: string; mime: string | null; size_bytes: number | null;
            posted_times: number; also_channels: number;
            ocr_text: string | null; ocr_state: string | null }[];
}

/**
 * The six numbers a case file opens with.
 *
 * Every one is computed server-side. Two are not row counts: `websites` excludes mainstream
 * platforms and team-suppressed domains, and `websites_live` counts probe verdicts — an
 * unprobed domain is not a dead one. Both rules live in the domain layer, and a screen
 * re-deriving them here would be a second definition that drifts.
 */
export interface CaseOverview {
  channel_id: number;
  members: number | null;
  messages_stored: number;
  websites: number;
  /** Mainstream or suppressed domains not counted. Stated, never silently dropped. */
  websites_hidden: number;
  websites_live: number;
  /** How many were probed at all. Live out of checked, not live out of all. */
  websites_checked: number;
  /** The `file` kind specifically — documents and APKs, not every payload. */
  attachments: number;
  media_by_kind: Record<string, number>;
  media_window: number;
  signals_scored: number;
}

/** Whether this machine can produce a container, and why not when it cannot. */
export interface ReportFormat {
  format: string;
  available: boolean;
  why: string | null;
}

export const investigation = {
  overview: (channelId: number) =>
    api.get<CaseOverview>(`/api/channels/${channelId}/overview`),
  reportFormats: () => api.get<{ formats: ReportFormat[] }>("/api/reports/formats"),
  channel: (id: number) => api.get<ChannelDetail>(`/api/channels/${id}`),
  evidence: (id: number) => api.get<ChannelEvidence>(`/api/channels/${id}/evidence`),
  websites: (id: number) => api.get<ChannelWebsites>(`/api/channels/${id}/websites`),
  network: (id: number) => api.get<ChannelNetwork>(`/api/channels/${id}/network`),
  cluster: (id: number) => api.get<Cluster>(`/api/channels/${id}/cluster`),
  promotions: (id: number) =>
    api.get<{ outbound: Promotion[]; inbound: Promotion[] }>(`/api/channels/${id}/promotions`),
  messages: (id: number, limit = 300, offset = 0) =>
    api.get<{ items: Message[]; total: number; limit: number; offset: number }>(
      `/api/channels/${id}/messages?limit=${limit}&offset=${offset}`,
    ),
  media: (id: number, limit = 300) =>
    api.get<{ count: number; items: MediaItem[] }>(`/api/channels/${id}/media?limit=${limit}`),
  probe: (targets: string[]) =>
    api.post<{ checked: number; tally: Record<string, number>; results: WebsiteStatus[] }>(
      "/api/websites/probe",
      { targets },
    ),
  setRisk: (id: number, classification: string, score: number | null, reason: string) =>
    api.post<unknown>(`/api/channels/${id}/risk`, { classification, score, reason }),
  clearRisk: (id: number) =>
    request<unknown>(`/api/channels/${id}/risk`, { method: "DELETE" }),
  rescore: (id: number) => api.post<{ message?: string }>(`/api/channels/${id}/rescore`),
  recheck: (id: number) => api.post<Record<string, unknown>>(`/api/channels/${id}/recheck`),
  suppress: (domains: string[], reason: string) =>
    api.post<unknown>("/api/domains/suppress", { domains, reason }),
  unsuppress: (domains: string[]) => api.post<unknown>("/api/domains/unsuppress", { domains }),
  suppressed: () =>
    api.get<{ count: number; domains: string[] }>("/api/domains/suppressed"),
  find: (q: string) =>
    api.get<{ query: string; count: number; channels: SearchChannel[] }>(
      `/api/channels?q=${encodeURIComponent(q)}`,
    ),
};

// ------------------------------------------------------------------------ control center

/**
 * One task a worker is executing right now.
 *
 * `silent_for` is seconds since the last progress report, measured on the DATABASE's clock —
 * three workers have three clocks, and "no update for ten minutes" is precisely the reading
 * that must not come from the machine that has gone quiet. A hung worker keeps its claim and
 * keeps reporting itself healthy; this is what shows it.
 */
export interface ActiveTask {
  task_id: number;
  task_type: string;
  /** Null on a resolve, which has not decided which channel it is yet. */
  channel_id: number | null;
  target: string | null;
  assigned_to: number | string | null;
  started_at: string | null;
  progress_at: string | null;
  silent_for: number | null;
  /** Somebody has asked this fetch to finish early; the worker has not reached the check yet. */
  stop_requested: boolean;
  stop_requested_by: string | null;
  stage: string | null;
  done: number | null;
  total: number | null;
  note: string | null;
}

export interface ControlOverview {
  /** A running worker PROCESS decides this — never the CLAIMED count. */
  crawling: boolean;
  workers_running: number;
  workers_total: number;
  channels: Record<string, number>;
  tasks: Record<string, number>;
  tasks_by_type: Record<string, Record<string, number>>;
  entities: Record<string, number>;
  risk: Record<string, number>;
  active_tasks: ActiveTask[];
  recent: { task_id: number; task_type: string; status: string; target: string | null;
            finished_at: string | null }[];
  /** How long an abandoned claim blocks its channel before the queue takes it back. */
  lease_hours: number;
}

export interface QueueFailure {
  task_id: number;
  task_type: string;
  status: string;
  retry_count: number;
  target: string | null;
  /** Blank means it failed before the reason was recorded. */
  why: string | null;
  when: string | null;
}

export interface QueueView {
  summary: Record<string, number>;
  failures: QueueFailure[];
  recent: Record<string, unknown>[];
}

export interface Tunable {
  key: string;
  kind: "int" | "float" | "bool";
  minimum: number | null;
  maximum: number | null;
  note: string;
  value: number | boolean | null;
}

export interface CrawlAccount {
  session: string;
  name: string;
  /** The database's name for it. The two rosters disagree, and neither is authoritative. */
  db_name: string | null;
  account_id: number | null;
  /** Which rosters know this account: "machine", "database", or both. */
  known_to: string[];
  /** False for an account the database knows that has no session file on this machine. */
  runnable_here: boolean;
  /** The DATABASE's flag. False means the account was taken out of use and keeps its
   *  channel_access. Null when only this machine knows the account. */
  is_active: boolean | null;
  phone: string | null;
  running: boolean;
  pid: number | null;
  uptime: number | null;
  bound_run: string | null;
  /** A real check against the session file. Null when there is no session here to check. */
  authorized: boolean | null;
  db_status: string | null;
  flood_until: string | null;
  resolves_used: number | null;
  /** What the LIVE process uses. Null means it started before this was recorded. */
  live_budget: number | null;
  live_invite_budget: number | null;
  configured_budget: number | null;
  /** The cap is read once at startup, so an edit applies to the next start. */
  budget_drift: boolean;
  log_tail: string[];
  has_log: boolean;
  /** Taken off the list by an operator. Nothing was deleted — the row keeps its channel
   *  access, and signing the account in puts it back. */
  removed: boolean;
}

export interface OcrView {
  queue: { pending: number; leased: number; done: number; failed: number;
           skipped: number; total: number; outstanding: number };
  workers: { worker_id: number; name: string; is_active: boolean;
             last_seen_at: string | null; claimed: number | null;
             completed: number | null }[];
  /** Channels whose images were read after they were last scored. Null if the count failed. */
  rescore_pending: number | null;
}

/** A session name typed by an operator, on its way into a URL path. */
function account(session: string): string {
  return encodeURIComponent(session);
}

/** A roster entry. `api_hash` travels up and is never sent back down. */
export interface AccountDetails {
  name: string;
  phone: string;
  api_id: number | null;
  api_hash: string;
  resolves_per_hour: number | null;
}

/**
 * One step of the interactive Telegram login.
 *
 * `already` means the session was signed in the whole time — a distinct answer from `ok`,
 * because nothing was sent to the phone and no code is coming.
 */
export interface LoginStep {
  session: string;
  status: "already" | "code_sent" | "ok" | "need_2fa" | "error";
  message: string;
}

export const control = {
  /** Just the executing tasks. Cheap enough to poll; the overview counts six tables. */
  active: () =>
    api.get<{ active_tasks: ActiveTask[]; stop_checked_every: number }>(
      "/api/control/active",
    ),
  overview: () => api.get<ControlOverview>("/api/control/overview"),
  queue: () => api.get<QueueView>("/api/queue"),
  tuning: () =>
    api.get<{ tunables: Tunable[]; overrides_present: boolean; overrides: string | null }>(
      "/api/settings/crawl",
    ),
  saveTuning: (values: Record<string, number | boolean>) =>
    api.post<{ saved?: unknown; problems?: string[] }>("/api/settings/crawl", { values }),
  accounts: (includeRemoved = false) =>
    api.get<{ accounts: CrawlAccount[]; removed_count: number }>(
      `/api/telegram-accounts?include_removed=${includeRemoved}`),
  startWorker: (session: string) => api.post<unknown>(`/api/workers/${session}/start`, {}),
  stopWorker: (session: string) => api.post<unknown>(`/api/workers/${session}/stop`),
  startAll: () => api.post<{ results: unknown }>("/api/workers/start-all"),
  stopAll: () => api.post<{ results: unknown }>("/api/workers/stop-all"),
  retryFailed: () => api.post<{ retried: number }>("/api/queue/retry-failed"),
  clearPending: () => api.post<{ cleared: number }>("/api/queue/clear-pending"),
  reclassify: () => api.post<Record<string, unknown>>("/api/reclassify"),
  ocr: () => api.get<OcrView>("/api/ocr"),
  addOcrWorker: (name: string) =>
    api.post<{ name: string; token: string }>("/api/ocr/workers", { name }),
  setOcrWorkerActive: (id: number, is_active: boolean) =>
    api.post<unknown>(`/api/ocr/workers/${id}/active`, { is_active }),
  requeueFailedImages: () => api.post<{ requeued: number }>("/api/ocr/requeue-failed"),
  setRateLimit: (session: string, resolves_per_hour: number) =>
    api.post<unknown>(`/api/telegram-accounts/${account(session)}/rate-limit`, { resolves_per_hour }),
  saveAccount: (session: string, body: AccountDetails) =>
    api.put<{ saved: boolean; message: string }>(`/api/telegram-accounts/${account(session)}`, body),
  removeAccount: (session: string, deleteSessionFile: boolean) =>
    api.del<{ removed: boolean; message: string }>(
      `/api/telegram-accounts/${account(session)}?delete_session_file=${deleteSessionFile}`,
    ),
  restoreAccount: (session: string) =>
    api.post<{ restored: boolean; changed: boolean }>(
      `/api/telegram-accounts/${account(session)}/restore`),
  loginBegin: (session: string, body: { phone: string; api_id: number | null; api_hash: string }) =>
    api.post<LoginStep>(`/api/telegram-accounts/${account(session)}/login/begin`, body),
  loginCode: (session: string, code: string) =>
    api.post<LoginStep>(`/api/telegram-accounts/${account(session)}/login/code`, { code }),
  loginPassword: (session: string, password: string) =>
    api.post<LoginStep>(`/api/telegram-accounts/${account(session)}/login/password`, { password }),
  loginCancel: (session: string) =>
    api.post<unknown>(`/api/telegram-accounts/${account(session)}/login/cancel`),
};

/** One operation's guard, as the API derives it from the code that enforces it. */
export interface Guard {
  /** The Action required, or null when any credential may call the endpoint. */
  permission: string | null;
  /** Which principals hold that Action. Computed from the grant table, not stated per route. */
  roles: string[];
}

export interface OpenApiSchema {
  openapi: string;
  info: { title: string; version: string; summary?: string; description?: string };
  paths: Record<string, Record<string, OpenApiOperation>>;
  components?: { schemas?: Record<string, unknown> };
}

export interface OpenApiOperation {
  tags?: string[];
  summary?: string;
  description?: string;
  operationId?: string;
  parameters?: {
    name: string;
    in: string;
    required?: boolean;
    description?: string;
    schema?: Record<string, unknown>;
  }[];
  requestBody?: { required?: boolean; content: Record<string, { schema: Record<string, unknown> }> };
  responses?: Record<string, { description?: string }>;
}

export interface ApiReference {
  openapi: OpenApiSchema;
  /** Keyed "METHOD /path", the way a caller already has the two values to hand. */
  guards: Record<string, Guard>;
  limits: {
    rechecks_per_hour: number;
    window_seconds: number;
    logins_per_window: number;
    login_window_seconds: number;
  };
}

export const reference = {
  get: () => api.get<ApiReference>("/api/reference"),
};

/** One poll of a worker's log. `offset` is what to send back to get only what arrives next. */
export interface WorkerLog {
  session: string;
  lines: string[];
  /** A byte offset for a file, an opaque cursor for a journal unit. Echoed back, never read. */
  offset: number | string;
  size: number;
  /** The worker restarted and this is a new file: what came before is gone. */
  rotated: boolean;
  /** More arrived than one poll may carry, so a gap was jumped. */
  skipped: boolean;
  /** The worker has never run on this machine, which is not the same as having said nothing. */
  missing: boolean;
}

export const workers = {
  log: (session: string, offset?: number) =>
    api.get<WorkerLog>(
      // Omitted, not sent empty: `offset=` is an empty string to FastAPI and fails int
      // parsing, so a client that always appends it gets a 422 on its very first poll.
      `/api/workers/${encodeURIComponent(session)}/log` +
        (offset === undefined ? "" : `?offset=${offset}`),
    ),
};


/** What the console's own machine could spare for OCR, measured on each request. */
export interface LocalOcr {
  cores: number;
  load_average: number;
  available_ram_mb: number;
  /** How many readers the machine recommends, after holding cores back for the crawl. */
  recommended: number;
  /** Which measurement produced that number. Shown when it is zero, which is when it matters. */
  reason: string;
  /** The engine's version string, or null when it is not installed. */
  tesseract: string | null;
  /** Whether the OCR pull API answers. Null when it was not checked. */
  api_reachable: boolean | null;
  running: number;
  readers: { index: number; pid: number }[];
  /** The most this machine will physically allow. The operator chooses anywhere up to it. */
  max_instances: number;
}

/** One channel whose verdict moved once its image text was folded in. */
export interface RescoredChannel {
  channel_id: number;
  risk_before: number | null;
  risk_after: number | null;
  was: string | null;
  now: string | null;
}

export const localOcr = {
  status: () => api.get<LocalOcr>("/api/ocr/local"),
  start: (instances: number) =>
    api.post<{ requested: number; allowed: number; started: number; running: number;
               note: string; messages: string[]; recommended: number;
               above_recommended: boolean }>("/api/ocr/local", { instances }),
  stop: () => api.post<{ stopped: number; running: number }>("/api/ocr/local/stop"),
  rescore: () =>
    api.post<{ checked: number; changed: RescoredChannel[] }>("/api/ocr/rescore"),
};

// ----------------------------------------------------------------- the labelling study
// A contained experiment: building the hand-labelled gold set for the evidence-budget
// study. It reads `public` and writes only the `research` schema, so nothing here can
// change what the crawl does. Removable whole when the study is finished.

/** One post shown on a labelling card. */
export interface LabelPost {
  message_id: number;
  at: string | null;
  text: string;
  has_media: boolean;
}

/**
 * One channel to judge.
 *
 * **It deliberately carries no risk score and no classification.** The gold set exists to be
 * independent of the classifier the study evaluates, and a labeller who can see the machine's
 * answer drifts towards agreeing with it. The API strips those columns; this type not having
 * them is the second half of the same rule.
 */
export interface LabelCard {
  channel_id: number;
  username: string | null;
  title: string | null;
  description: string | null;
  member_count: number | null;
  language: string | null;
  is_broadcast: boolean | null;
  first_seen: string | null;
  last_crawled: string | null;
  /** Where this channel sits in the fixed cohort order, 0-999. Shared by every labeller. */
  position: number;
  /** On a review card, the verdict this analyst gave before. Null on a fresh one. */
  previous: string | null;
  /** The budget this card is opened at — the reader sees the `rung` most recent posts. */
  rung: number | null;
  /** The next budget up, or null at the top of the ladder. */
  next_rung: number | null;
  counts: { messages: number; with_text: number; words: number };
  posts: LabelPost[];
}

export interface LabelProgress {
  cohort: number;
  /** Channels at least one person has judged. */
  labelled: number;
  /** This analyst's own count. */
  mine: number;
  /** Channels at least two people have judged — the denominator for `disagreements`. */
  comparable: number;
  disagreements: number;
  by_labeller: { labelled_by: string; verdict: string; n: number }[];
  /**
   * The question every labeller answers, served from `domain/policy/labelling`.
   *
   * Never written into this app. Several people answer it independently, so a page carrying
   * its own copy of the wording would be a second definition of the study's central variable.
   */
  criterion: string;
  not_money_gaming: string[];
  language_note: string;
  /** The reveal steps, identical to the machine ladder so the two curves are comparable. */
  rungs: number[];
  /** How far a reader must go before `no` is accepted. Absence cannot be shown from five. */
  min_rung_for_no: number;
  /** Cohort channels that actually hold messages to read upward through. */
  reachable: number;
  /** What THIS labeller was given. 0 means the work has not been divided yet. */
  assigned: number;
  /** How many of those are the shared head everybody judges. */
  core: number;
  /** Whether the cohort has been divided at all. `divided && assigned === 0` is "none of it
   *  went to you", which is not the same as "you are finished". */
  divided: boolean;
  /** Where readers stopped, per verdict. A `yes` stops; a `no` runs out. */
  stopping: { verdict: string; n: number; median: number | null; p90: number | null }[];
}

export const labelling = {
  /** Every analyst walks the same cohort in the same order; nothing is handed out exclusively. */
  next: () =>
    api.get<{ done: boolean; card: LabelCard | null }>("/api/research/labelling/next"),
  /** More of the SAME channel, one rung further. Never re-serves the queue. */
  posts: (channelId: number, rung: number) =>
    api.get<{ card: LabelCard }>(
      `/api/research/labelling/posts?channel_id=${channelId}&rung=${rung}`),
  /** Walk back over what you already judged, to change your mind. `after` is a cohort position. */
  review: (after: number) =>
    api.get<{ done: boolean; card: LabelCard | null }>(
      `/api/research/labelling/review?after=${after}`),
  record: (channel_id: number, verdict: string, seconds: number,
           stop: { rung: number; messages_seen: number; words_seen: number }) =>
    api.post<{ ok: boolean; progress: LabelProgress }>(
      "/api/research/labelling/verdict",
      { channel_id, verdict, seconds, protocol: "progressive", ...stop }),
  undo: () =>
    api.post<{ undone: { channel_id: number; verdict: string } | null; progress: LabelProgress }>(
      "/api/research/labelling/undo"),
  progress: () => api.get<LabelProgress>("/api/research/labelling/progress"),
};

// ------------------------------------------------------------------------- complaints

/** One complaint in the work queue, with how its channels are going. */
export interface ComplaintCase {
  complaint_number: number;
  filed_by: string | null;
  received_at: string | null;
  last_added_at: string | null;
  submissions: number | null;
  note: string | null;
  targets: number | null;
  /** `{state: n}` over the channels it names. Derived on read, never stored. */
  states: Record<string, number>;
  /** `{not_sent|delivered|retrying|dead: n}` -- what we have told their tool. */
  deliveries: Record<string, number>;
}

/** One channel a complaint names: what was filed, what it became, and what we told them. */
export interface ComplaintTarget {
  raw: string;
  kind: string | null;
  identifier: string | null;
  channel_id: number | null;
  state: string;
  report_available: boolean;
  /** Set aside by our own name gate or awaiting an admin's approval. A person has to look. */
  needs_review: boolean;
  rejected_reason: string | null;
  title: string | null;
  username: string | null;
  risk_score: number | null;
  classifier_result: string | null;
  restricted: boolean | null;
  status_state: string | null;
  messages: number | null;
  member_count: number | null;
  last_crawled: string | null;
  added_at: string | null;
  job_id: string | null;
  delivery: string | null;
  delivery_attempts: number | null;
  delivery_error: string | null;
  delivery_status: number | null;
  delivered_at: string | null;
  delivery_next_attempt_at: string | null;
}

export const complaints = {
  list: (limit = 200) =>
    api.get<{ complaints: ComplaintCase[] }>(`/api/complaints?limit=${limit}`),
  status: (complaintNumber: number) =>
    api.get<ComplaintCase & { counts: Record<string, number>; targets: ComplaintTarget[] }>(
      `/api/complaints/${complaintNumber}`),
  /**
   * Queues the delivery again, for one target or -- with no channel -- for every settled
   * target on the complaint. The dispatcher sends it on its next pass; this does not, and the
   * report it attaches is rendered then, so a re-send carries the current case file.
   */
  resend: (complaintNumber: number, channel?: string) =>
    api.post<{ queued: boolean | number; attempts?: number | null; channels?: string[] }>(
      `/api/complaints/${complaintNumber}/resend`, channel ? { channel } : {}),
};


// ------------------------------------------------------------------------- diagnostics

/** One log this machine keeps, and the question it answers. Admin only. */
export interface DiagnosticStream {
  stream: string;
  label: string;
  asks: string;
  note: string;
  source: string;
}

export const diagnostics = {
  streams: () => api.get<{ streams: DiagnosticStream[] }>("/api/diagnostics/streams"),
  // The tail itself is not fetched here. `LogTail` owns the offset and builds the URL where
  // it is used, exactly as the worker panels do -- the browser issues that request, not this
  // client, and a path hidden behind a helper here is one nothing can see is still reached.
};
