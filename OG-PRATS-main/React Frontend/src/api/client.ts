import axios, { type AxiosInstance, type InternalAxiosRequestConfig } from "axios";

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";
console.log(`[API] Configured base URL: ${API_BASE_URL}${import.meta.env.VITE_API_BASE_URL ? "" : " (default — no VITE_API_BASE_URL set in .env)"}`);

export interface ApiEnvelope<T> {
  success: boolean;
  message: string;
  data: T;
  meta?: Record<string, unknown>;
}

export class ApiError extends Error {
  statusCode: number | null;
  code: string | null;

  constructor(message: string, statusCode: number | null = null, code: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.statusCode = statusCode;
    this.code = code;
  }
}

let accessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

/** Called once at app startup, and again whenever a 401 forces a refresh.
 * Kept as a settable callback (rather than importing the auth module
 * directly) to avoid a circular import between the client and the auth
 * context that owns the actual refresh call. */
let refreshHandler: (() => Promise<string | null>) | null = null;

export function setRefreshHandler(handler: () => Promise<string | null>): void {
  refreshHandler = handler;
}

/** Called when a refresh genuinely fails (refresh token itself invalid/expired)
 * -- the caller is responsible for redirecting to login. */
let onAuthFailure: (() => void) | null = null;

export function setOnAuthFailure(handler: () => void): void {
  onAuthFailure = handler;
}

const client: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  // Axios's own default array serialization produces `status[]=pending`
  // (bracket-suffixed keys). FastAPI's `Query(list[str] | None)` params
  // (status/platform filters on /work-items, /complaints, etc.) only bind
  // from REPEATED plain keys -- `status=pending&status=completed` -- and
  // silently resolve to `None` for the bracket form, with no error on
  // either side. That silent None is exactly what let a checked status
  // filter appear to do nothing: the request looked fine, the backend
  // just never saw it. `indexes: null` makes every array param serialize
  // as repeated plain keys instead, matching what FastAPI expects.
  paramsSerializer: { indexes: null },
});

client.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

client.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    const isAuthEndpoint = typeof originalRequest?.url === "string" && originalRequest.url.startsWith("/auth/");

    if (error.response?.status === 401 && !isAuthEndpoint && !originalRequest._retried && refreshHandler) {
      originalRequest._retried = true;

      // Coalesce concurrent 401s into a single refresh call -- several
      // components can fire requests around the same moment an access
      // token expires; only the first should actually hit /auth/refresh.
      if (!refreshInFlight) {
        refreshInFlight = refreshHandler().finally(() => {
          refreshInFlight = null;
        });
      }

      const newToken = await refreshInFlight;
      if (newToken) {
        originalRequest.headers.Authorization = `Bearer ${newToken}`;
        return client(originalRequest);
      }

      onAuthFailure?.();
      return Promise.reject(new ApiError("Session expired. Please sign in again.", 401));
    }

    const attemptedUrl = `${error.config?.baseURL ?? API_BASE_URL}${error.config?.url ?? ""}`;
    const isNetworkLevelFailure = !error.response; // no response at all -- backend unreachable, wrong URL, or CORS block
    const message = error.response?.data?.message
      || (isNetworkLevelFailure ? `Could not reach ${attemptedUrl} — check the backend is running and VITE_API_BASE_URL is correct.` : error.message)
      || "Request failed.";
    const code = error.response?.data?.code || null;
    return Promise.reject(new ApiError(message, error.response?.status ?? null, code));
  },
);

export async function apiGet<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  const response = await client.get<ApiEnvelope<T>>(url, { params });
  return response.data.data;
}

/** For endpoints that return their response_model directly, with no
 * {success, message, data} envelope -- Report Intelligence's
 * public_router is documented as a shared-service boundary other
 * modules may already consume in this exact shape, so the endpoint
 * itself isn't changed; the client is fixed to match its real
 * contract instead of assuming every endpoint is enveloped. */
export async function apiGetRaw<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  const response = await client.get<T>(url, { params });
  return response.data;
}

/** Use when the caller needs `meta` (e.g. pagination) alongside `data` --
 * the plain apiGet above discards meta entirely, which is fine for
 * single-object endpoints but wrong for paginated lists. */
export async function apiGetWithMeta<T>(url: string, params?: Record<string, unknown>): Promise<ApiEnvelope<T>> {
  const response = await client.get<ApiEnvelope<T>>(url, { params });
  return response.data;
}

/** For binary file downloads (PDFs, etc.) -- these are NOT JSON envelopes,
 * so this deliberately bypasses the envelope-unwrapping every other
 * function here does. */
export async function apiGetBlob(url: string): Promise<Blob> {
  const response = await client.get(url, { responseType: "blob" });
  return response.data;
}

/** The correct, two-step flow for opening an already-downloaded report:
 * first exchange the report_link_id for a short-lived signed file_url
 * (GET .../file-token), then fetch that URL directly (GET .../file?token=...).
 * This never creates or submits anything -- it only opens a report that
 * already exists. Replaces an earlier, incorrect direct GET to
 * .../download, which is actually a POST-only endpoint that triggers a
 * background download-and-ingest job, not a file-serving route -- that
 * mismatch was the exact cause of the reported 405 in three separate
 * places (Daily Reports, Complaint Details, Platform Work Items). */
export async function viewDailyReport(reportLinkId: string): Promise<void> {
  let fileUrl: string;
  try {
    const tokenResponse = await apiGet<{ file_url: string; expires_in_seconds: number }>(
      `/daily-reports/${reportLinkId}/file-token`,
    );
    fileUrl = tokenResponse.file_url;
  } catch (err) {
    // Same defensive shape as viewReportIntelligenceDocument below --
    // never let a failed/malformed token response surface as a raw
    // "Cannot destructure..." error. This 404s only when the report
    // record itself doesn't exist.
    throw new Error("Report could not be found.");
  }
  try {
    const blob = await apiGetBlob(fileUrl);
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    throw new Error("Report record found, but the report file is not available.");
  }
}

/** Report Intelligence documents use a genuinely separate, already-built
 * secure file-viewing endpoint (under /report-intelligence, not
 * /prototype/report-intelligence where search lives) -- confirmed by
 * reading public_router.py directly rather than assuming it didn't
 * exist. Same two-step token pattern as viewDailyReport, different
 * underlying record type (ReportIntelligenceDocument, not ReportLink). */
export async function viewReportIntelligenceDocument(reportId: string): Promise<void> {
  let fileUrl: string;
  try {
    const tokenResponse = await apiGetRaw<{ file_url: string; expires_in_seconds: number }>(
      `/report-intelligence/reports/${reportId}/file-token`,
    );
    fileUrl = tokenResponse.file_url;
  } catch (err) {
    // This 404s only when the report RECORD itself doesn't exist
    // (confirmed via _load_document in issue_file_view_token) -- the
    // file-existence check happens in the second call below, not here.
    throw new Error("Report could not be found.");
  }
  try {
    const blob = await apiGetBlob(fileUrl);
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    // This 404s when the record exists but the file is missing on disk
    // (confirmed via the file_path.is_file() check in get_report_file).
    throw new Error("Report record found, but the report file is not available.");
  }
}

export async function apiPost<T>(url: string, body?: unknown, params?: Record<string, unknown>): Promise<T> {
  const response = await client.post<ApiEnvelope<T>>(url, body, { params });
  return response.data.data;
}

export async function apiPostFormData<T>(url: string, formData: FormData): Promise<T> {
  const response = await client.post<ApiEnvelope<T>>(url, formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return response.data.data;
}

export async function apiPatch<T>(url: string, body?: unknown): Promise<T> {
  const response = await client.patch<ApiEnvelope<T>>(url, body);
  return response.data.data;
}

export async function apiPut<T>(url: string, body?: unknown): Promise<T> {
  const response = await client.put<ApiEnvelope<T>>(url, body);
  return response.data.data;
}

export async function apiDelete<T>(url: string): Promise<T> {
  const response = await client.delete<ApiEnvelope<T>>(url);
  return response.data.data;
}

export default client;
