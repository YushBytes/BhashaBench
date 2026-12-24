/**
 * The API's response shapes, transcribed from `backend/app/schemas/`.
 *
 * No field appears here that the API does not return, and a field the API
 * returns as `null` because nothing measured it is typed `| null` and shown
 * as unknown - never as zero. Only what the interface uses is transcribed;
 * the full contract is the backend's OpenAPI document.
 */

// -- Accounts (backend/app/schemas/auth.py) ----------------------------------

export type Role = "owner" | "admin" | "member" | "viewer";

export interface SessionUser {
  id: string;
  email: string;
  display_name: string;
}

/** `POST /auth/login` with `session_type: "cookie"`: `token` is always null,
 *  because the token is set as an HttpOnly cookie and never shown to script. */
export interface LoginResult {
  user: SessionUser;
  expires_at: string;
  session_type: "cookie" | "bearer";
  token: string | null;
}

export interface Me {
  user: SessionUser;
  /** No bot can be tested until the address is confirmed. */
  email_confirmation_needed: boolean;
}

export interface WorkspaceRead {
  id: string;
  name: string;
  /** The caller's own role here. */
  role: Role;
}

export interface ProjectRead {
  id: string;
  workspace_id: string;
  name: string;
}

export interface PasswordChangeResult {
  other_sessions_revoked: number;
}

// -- Connected bots (backend/app/schemas/integration.py) ---------------------

export type IntegrationProtocol = "http" | "ws_voice" | "custom";

/** How a `custom` bot takes a message and gives its reply. A path is the
 *  object keys and list positions leading to a value. */
export interface MessageFormat {
  example: Record<string, unknown>;
  message_path: (string | number)[];
  reply_path: (string | number)[];
  session_path: (string | number)[] | null;
  /** `null` when we make the conversation id. */
  reply_session_path: (string | number)[] | null;
  key_in: "bearer" | "header" | "none";
  key_header: string | null;
}

/** A question every test asks, and what a right reply contains. */
export interface BotFact {
  question: string;
  answer: string;
}

export interface BotIntegration {
  id: string;
  project_id: string;
  name: string;
  protocol: IntegrationProtocol;
  url: string;
  /** Set for a `custom` bot, `null` for the others. */
  message_format: MessageFormat | null;
  /** The key's last four characters, never more, and empty when the bot has
   *  no key. The key is never returned. */
  credential_hint: string;
  default_language: string;
  facts: BotFact[];
  bookings_url: string | null;
  /** `null` when the booking list needs no key. */
  bookings_credential_hint: string | null;
  check_status: "unverified" | "connected" | "failed";
  last_check: {
    outcome: string;
    message: string;
    /** A text bot's answer is in `reply` when it gave one. */
    detail: { reply?: string };
  } | null;
}

export interface IntegrationCheck {
  integration: BotIntegration;
  ok: boolean;
}

export interface CreateIntegrationBody {
  name: string;
  protocol: IntegrationProtocol;
  url: string;
  token: string;
  default_language: string;
  message_format: MessageFormat | null;
  facts: BotFact[];
  bookings_url?: string;
  bookings_token?: string;
}

export interface UpdateIntegrationBody {
  name?: string;
  url?: string;
  /** A replacement; omit to keep the stored one. */
  token?: string;
  protocol?: IntegrationProtocol;
  message_format?: MessageFormat | null;
  /** Replaces the whole list; omit to keep it. */
  facts?: BotFact[];
  /** Empty removes the list and its key; omit to keep it. */
  bookings_url?: string;
  bookings_token?: string;
}

// -- Bot tests (backend/app/schemas/bot_test.py) -----------------------------

export interface TestPack {
  key: string;
  version: number;
  name: string;
  description: string;
  languages: string[];
  cases: { key: string; title: string; question: string }[];
}

export type CaseStatus = "waiting" | "running" | "passed" | "failed" | "unjudged";

export interface BotTestSummary {
  id: string;
  project_id: string;
  /** `null` once the bot was removed. */
  integration_id: string | null;
  bot_name: string;
  pack: string;
  pack_name: string;
  pack_version: number;
  languages: string[];
  status: "running" | "completed" | "cancelled";
  created_at: string;
  finished_at: string | null;
  total: number;
  passed: number;
  failed: number;
  /** Ended for a reason that says nothing about the bot; in neither count. */
  unjudged: number;
}

export interface Finding {
  kind: string;
  severity: "problem" | "warning" | "unjudged";
  title: string;
  detail: string;
  run_ids: string[];
}

export interface TestCase {
  run_id: string;
  case: string;
  title: string;
  question: string;
  language: string;
  status: CaseStatus;
  reason: string | null;
}

export interface BotTest extends BotTestSummary {
  /** Spoken with the bot: its replies are what we heard, and can be played. */
  voice: boolean;
  findings: Finding[];
  cases: TestCase[];
  /** `null` until a reply was measured. */
  reply_time: { typical_ms: number; slowest_ms: number; replies: number; slow_after_ms: number } | null;
  changes: {
    previous_test_id: string;
    previous_finished_at: string | null;
    fixed: string[];
    broken: string[];
  } | null;
  not_checked: string[];
}

// -- One conversation (backend/app/schemas/pipeline.py) ----------------------

export interface RunTurn {
  index: number;
  speaker: string;
  /** `null` when we could not read the reply. Deliberately distinct from
   *  `""`, which means the bot said nothing. */
  text: string | null;
  rule_ids: string[];
}

export interface RunTurns {
  run_id: string;
  turns: RunTurn[];
}

/** `off`: this server has no local AI model. Never part of a result. */
export interface Opinion {
  status: "off" | "none" | "reading" | "done" | "failed";
  model: string | null;
  problem: string | null;
  judgements: { question: string; answer: "pass" | "fail" | "uncertain"; reason: string; turns: number[] }[];
}
