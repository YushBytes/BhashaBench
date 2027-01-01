/**
 * The one place the frontend talks to the API.
 *
 * Every call goes through `request`, so timeouts, the error envelope and the
 * "backend is not running" case are handled once rather than per page.
 *
 * **There is no mock mode and no fallback data.** A failed call surfaces as
 * an `ApiError` the UI renders as an error state. Returning plausible-looking
 * data when the backend is unreachable would make a broken deployment look
 * like a working one, which is the single thing this product may not do.
 *
 * **Sessions (Phase 14).** The browser talks only to its own origin: Next
 * rewrites `/api/v1/*` to the backend (`next.config.ts`), so the API's
 * HttpOnly session cookie is first-party and is sent automatically - this
 * module never sees the token. On the server, `lib/api/server.ts` reads the
 * cookie from the incoming request and passes it in `headers`; it calls no
 * route itself.
 */

import type {
  BotIntegration,
  BotTest,
  BotTestSummary,
  CreateIntegrationBody,
  CreatePlanBody,
  FormatDetection,
  IntegrationCheck,
  LoginResult,
  Me,
  Opinion,
  PasswordChangeResult,
  PlannedTest,
  PlannedTestUpdate,
  ProfileDraft,
  ProjectRead,
  RunTurns,
  SessionUser,
  StartTestBody,
  TestPack,
  TestPlan,
  TestPlanSummary,
  UpdateIntegrationBody,
  WorkspaceRead,
} from "./types";

/** Where the backend lives, from the Next server's point of view. The
 *  browser never uses this: it calls its own origin and the rewrite proxies. */
export const BACKEND_URL =
  process.env.BACKEND_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";

function base(): string {
  return typeof window === "undefined" ? BACKEND_URL : window.location.origin;
}

const DEFAULT_TIMEOUT_MS = 15_000;

/**
 * A failed API call, carrying enough for the UI to say something true.
 *
 * `kind` separates the three failures that look alike in a `catch` and need
 * different words on screen: the server answered with an error, the server
 * could not be reached at all, or we gave up waiting.
 */
export class ApiError extends Error {
  readonly kind: "http" | "network" | "timeout";
  readonly status: number | null;
  readonly type: string | null;

  constructor(
    message: string,
    options: {
      kind: "http" | "network" | "timeout";
      status?: number | null;
      type?: string | null;
    },
  ) {
    super(message);
    this.name = "ApiError";
    this.kind = options.kind;
    this.status = options.status ?? null;
    this.type = options.type ?? null;
  }

  /** Whether retrying the same request could plausibly succeed. */
  get retryable(): boolean {
    if (this.kind !== "http") return true;
    return this.status === null || this.status >= 500;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  /** Query parameters. Undefined and null entries are dropped rather than
   *  sent as the strings "undefined" and "null". */
  query?: Record<string, string | number | boolean | undefined | null>;
  /** Next.js fetch caching. Server components pass a revalidate window;
   *  client components pass `no-store`. */
  cache?: RequestCache;
  revalidate?: number;
  /** Extra request headers. Server pages pass the session cookie here. */
  headers?: Record<string, string>;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(path.replace(/^\//, ""), `${base().replace(/\/$/, "")}/`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === "") continue;
      url.searchParams.set(key, String(value));
    }
  }
  return url.toString();
}

/** Pull the message out of the API's uniform error envelope. */
async function describeFailure(response: Response): Promise<ApiError> {
  let message = `The API returned ${response.status}.`;
  let type: string | null = null;
  try {
    const body = (await response.json()) as unknown;
    if (
      body &&
      typeof body === "object" &&
      "error" in body &&
      body.error &&
      typeof body.error === "object"
    ) {
      const detail = body.error as { message?: string; type?: string };
      if (detail.message) message = detail.message;
      if (detail.type) type = detail.type;
    }
  } catch {
    // A non-JSON error body is not itself an error worth reporting; the
    // status code is still the useful part.
  }
  return new ApiError(message, { kind: "http", status: response.status, type });
}

export async function request<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const {
    method = "GET",
    body,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    query,
    cache,
    revalidate,
    headers: extraHeaders,
  } = options;

  // Our own deadline, combined with any caller-supplied signal, so a slow
  // backend cannot leave a page spinning forever.
  const timer = AbortSignal.timeout(timeoutMs);
  const composed = signal ? AbortSignal.any([signal, timer]) : timer;

  // A FormData body (an audio upload) goes as multipart, and the browser sets
  // its own content type with the boundary; everything else is JSON.
  const multipart = typeof FormData !== "undefined" && body instanceof FormData;
  const init: RequestInit & { next?: { revalidate: number } } = {
    method,
    signal: composed,
    headers: {
      ...(body !== undefined && !multipart ? { "content-type": "application/json" } : {}),
      ...extraHeaders,
    },
    // Same-origin in the browser; the session cookie travels by itself.
    credentials: "same-origin",
    body: body === undefined ? undefined : multipart ? (body as FormData) : JSON.stringify(body),
  };
  if (cache) init.cache = cache;
  if (revalidate !== undefined) init.next = { revalidate };

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), init);
  } catch (cause) {
    if (timer.aborted) {
      throw new ApiError(
        `The API did not respond within ${Math.round(timeoutMs / 1000)} seconds.`,
        { kind: "timeout" },
      );
    }
    if (signal?.aborted) throw cause;
    throw new ApiError(
      `Could not reach the API at ${base()}. Is the backend running?`,
      { kind: "network" },
    );
  }

  if (!response.ok) throw await describeFailure(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

// ---------------------------------------------------------------------------
// Endpoints
//
// One function per route, named for what it fetches. No function here
// invents a path: each corresponds to a route in the generated OpenAPI
// document.
// ---------------------------------------------------------------------------

export const api = {
  // -- Account ------------------------------------------------------------

  login: (email: string, password: string, o?: RequestOptions) =>
    request<LoginResult>("/api/v1/auth/login", {
      ...o,
      method: "POST",
      // `cookie`: the token is set HttpOnly and never returned to script.
      body: { email, password, session_type: "cookie" },
    }),

  authOptions: (o?: RequestOptions) => request<{ signup_enabled: boolean; email_enabled: boolean }>("/api/v1/auth/options", o),

  signup: (
    body: { email: string; display_name: string; password: string; workspace_name: string },
    o?: RequestOptions,
  ) => request<SessionUser>("/api/v1/auth/signup", { ...o, method: "POST", body }),

  logout: (o?: RequestOptions) => request<void>("/api/v1/auth/logout", { ...o, method: "POST" }),

  me: (o?: RequestOptions) => request<Me>("/api/v1/auth/me", o),

  changePassword: (current: string, next: string, o?: RequestOptions) =>
    request<PasswordChangeResult>("/api/v1/auth/password", {
      ...o,
      method: "POST",
      body: { current_password: current, new_password: next },
    }),

  /** Answers the same whether or not the address has an account. */
  forgotPassword: (email: string, o?: RequestOptions) =>
    request<null>("/api/v1/auth/password/forgot", { ...o, method: "POST", body: { email } }),

  resetPassword: (token: string, password: string, o?: RequestOptions) =>
    request<void>("/api/v1/auth/password/reset", { ...o, method: "POST", body: { token, password } }),

  sendConfirmation: (o?: RequestOptions) => request<null>("/api/v1/auth/email/send", { ...o, method: "POST" }),

  confirmEmail: (token: string, o?: RequestOptions) =>
    request<void>("/api/v1/auth/email/confirm", { ...o, method: "POST", body: { token } }),

  deleteAccount: (password: string, o?: RequestOptions) =>
    request<void>("/api/v1/auth/delete-account", { ...o, method: "POST", body: { password } }),

  workspaces: (o?: RequestOptions) => request<WorkspaceRead[]>("/api/v1/workspaces", o),

  projects: (workspaceId: string, o?: RequestOptions) =>
    request<ProjectRead[]>(`/api/v1/workspaces/${workspaceId}/projects`, o),

  // -- Bots ---------------------------------------------------------------

  bots: (projectId: string, o?: RequestOptions) =>
    request<BotIntegration[]>(`/api/v1/projects/${projectId}/bot-integrations`, o),

  bot: (id: string, o?: RequestOptions) => request<BotIntegration>(`/api/v1/bot-integrations/${id}`, o),

  /** Saves only; contacts nothing. `startTest` is what reaches the bot. */
  createBot: (projectId: string, body: CreateIntegrationBody, o?: RequestOptions) =>
    request<BotIntegration>(`/api/v1/projects/${projectId}/bot-integrations`, { ...o, method: "POST", body }),

  /** Sends the bot a few messages to find its format. Saves nothing. */
  detectFormat: (projectId: string, body: { url: string; token: string }, o?: RequestOptions) =>
    request<FormatDetection>(`/api/v1/projects/${projectId}/bot-integrations/detect`, {
      ...o,
      method: "POST",
      body,
      timeoutMs: o?.timeoutMs ?? 60_000,
    }),

  updateBot: (id: string, body: UpdateIntegrationBody, o?: RequestOptions) =>
    request<BotIntegration>(`/api/v1/bot-integrations/${id}`, { ...o, method: "PATCH", body }),

  /** Sends the bot one message and says what came back. */
  checkBot: (id: string, o?: RequestOptions) =>
    request<IntegrationCheck>(`/api/v1/bot-integrations/${id}/check`, {
      ...o,
      method: "POST",
      timeoutMs: o?.timeoutMs ?? 60_000,
    }),

  deleteBot: (id: string, o?: RequestOptions) =>
    request<void>(`/api/v1/bot-integrations/${id}`, { ...o, method: "DELETE" }),

  profileDraft: (botId: string, o?: RequestOptions) =>
    request<ProfileDraft>(`/api/v1/bot-integrations/${botId}/profile-draft`, o),

  /** Starts it; the proposal comes later through `profileDraft`. */
  draftProfile: (botId: string, description: string, o?: RequestOptions) =>
    request<ProfileDraft>(`/api/v1/bot-integrations/${botId}/profile-draft`, { ...o, method: "POST", body: { description } }),

  // -- Tests written for one bot ------------------------------------------

  plans: (botId: string, o?: RequestOptions) => request<TestPlanSummary[]>(`/api/v1/bot-integrations/${botId}/test-plans`, o),

  plan: (id: string, o?: RequestOptions) => request<TestPlan>(`/api/v1/test-plans/${id}`, o),

  /** Starts the writing; the tests come later through `plan`. */
  createPlan: (botId: string, body: CreatePlanBody, o?: RequestOptions) =>
    request<TestPlanSummary>(`/api/v1/bot-integrations/${botId}/test-plans`, { ...o, method: "POST", body }),

  followUp: (testId: string, runId: string, o?: RequestOptions) =>
    request<TestPlanSummary>(`/api/v1/bot-tests/${testId}/follow-ups`, { ...o, method: "POST", body: { run_id: runId } }),

  deletePlan: (id: string, o?: RequestOptions) => request<void>(`/api/v1/test-plans/${id}`, { ...o, method: "DELETE" }),

  updatePlanned: (planId: string, key: string, body: PlannedTestUpdate, o?: RequestOptions) =>
    request<PlannedTest>(`/api/v1/test-plans/${planId}/tests/${key}`, { ...o, method: "PATCH", body }),

  removePlanned: (planId: string, key: string, o?: RequestOptions) =>
    request<void>(`/api/v1/test-plans/${planId}/tests/${key}`, { ...o, method: "DELETE" }),

  /** The AI words one situation again, while the person waits. */
  rewritePlanned: (planId: string, key: string, o?: RequestOptions) =>
    request<PlannedTest>(`/api/v1/test-plans/${planId}/tests/${key}/rewrite`, {
      ...o,
      method: "POST",
      timeoutMs: o?.timeoutMs ?? 40_000,
    }),

  // -- Tests --------------------------------------------------------------

  testPacks: (o?: RequestOptions) => request<TestPack[]>("/api/v1/test-packs", o),

  /** Checks the connection first, so it can take as long as the bot does. */
  startTest: (botId: string, body: StartTestBody, o?: RequestOptions) =>
    request<BotTest>(`/api/v1/bot-integrations/${botId}/tests`, {
      ...o,
      method: "POST",
      body,
      timeoutMs: o?.timeoutMs ?? 60_000,
    }),

  tests: (projectId: string, o?: RequestOptions) =>
    request<BotTestSummary[]>(`/api/v1/projects/${projectId}/bot-tests`, o),

  test: (id: string, o?: RequestOptions) => request<BotTest>(`/api/v1/bot-tests/${id}`, o),

  stopTest: (id: string, o?: RequestOptions) =>
    request<BotTest>(`/api/v1/bot-tests/${id}/cancel`, { ...o, method: "POST" }),

  conversation: (runId: string, o?: RequestOptions) =>
    request<RunTurns>(`/api/v1/test-runs/${runId}/turns`, o),

  opinion: (runId: string, o?: RequestOptions) => request<Opinion>(`/api/v1/test-runs/${runId}/opinion`, o),

  /** Starts it; the answer comes later through `opinion`. */
  askOpinion: (runId: string, o?: RequestOptions) =>
    request<Opinion>(`/api/v1/test-runs/${runId}/opinion`, { ...o, method: "POST" }),
};
