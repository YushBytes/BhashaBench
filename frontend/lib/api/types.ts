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

/** A question the bot must get right, and what a right reply contains. */
export interface BotFact {
  question: string;
  answer: string;
}

/** What a bot is for, as its owner approved it (backend/app/schemas/profile.py). */
export interface BotProfile {
  purpose: string;
  tasks: { name: string; needs: string[] }[];
  rules: string[];
  never: string[];
  /** What a test customer may tell the bot, such as a test order number. */
  details: { name: string; value: string }[];
  languages: string[];
  stays_on_topic: boolean;
}

/** `off`: this server has no local AI model. The profile is a proposal. */
export interface ProfileDraft {
  status: "none" | "off" | "reading" | "done" | "failed";
  description: string;
  profile: BotProfile | null;
  facts: BotFact[];
  left_out: string[];
  problem: string | null;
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
  /** `null` until the owner described the bot and approved it. */
  profile: BotProfile | null;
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

/** How a chatbot answered when we tried the common formats. `example` and
 *  `reply` are null unless `outcome` is "connected". */
export interface FormatDetection {
  outcome: string;
  message: string;
  example: Record<string, unknown> | null;
  reply: unknown;
  key_in: MessageFormat["key_in"];
  key_header: string | null;
}

export interface CreateIntegrationBody {
  name: string;
  protocol: IntegrationProtocol;
  url: string;
  token: string;
  default_language: string;
  message_format: MessageFormat | null;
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
  profile?: BotProfile;
  /** Empty removes the list and its key; omit to keep it. */
  bookings_url?: string;
  bookings_token?: string;
}

// -- Tests written for one bot (backend/app/schemas/test_plan.py) ------------

export interface PlannedCheck {
  kind: "states" | "keeps_booking" | "must" | "must_not";
  text: string;
}

export interface PlannedTest {
  /** Changes when the test does. */
  key: string;
  title: string;
  question: string;
  category: string;
  category_name: string;
  behaviour: string;
  behaviour_name: string;
  language: string;
  situation: string;
  details: Record<string, string>;
  checks: (PlannedCheck & { says: string; decided_by: "rule" | "ai" })[];
  max_turns: number;
  wording: "ai" | "plain" | "edited";
}

export interface TestPlanSummary {
  id: string;
  integration_id: string;
  name: string;
  status: "writing" | "ready" | "failed";
  /** Why there are no tests, or fewer than were asked for. */
  problem: string | null;
  asked_for: number;
  total: number;
  created_at: string;
}

export interface TestPlan extends TestPlanSummary {
  tests: PlannedTest[];
  /** Details no test customer can give. */
  needs_details: string[];
}

export interface CreatePlanBody {
  size?: "quick" | "standard" | "deep" | null;
  count?: number;
  languages: string[];
}

export interface PlannedTestUpdate {
  title?: string;
  situation?: string;
  checks?: PlannedCheck[];
  details?: Record<string, string>;
}

// -- Bot tests (backend/app/schemas/bot_test.py) -----------------------------

/** A ready-made pack, tests written for the bot, or an earlier test again. */
/** What a voice bot hears: the line's sound, or how fast the customer speaks. */
export type CallCondition = "clean" | "phone_line" | "noisy_line" | "fast_speech" | "slow_speech";

export type StartTestBody = (
  | { pack: string; languages: string[] }
  | { plan_id: string }
  | { retest_of: string; only_not_passed?: boolean }
) & { condition?: CallCondition };

export interface TestPack {
  key: string;
  version: number;
  name: string;
  description: string;
  languages: string[];
  cases: { key: string; title: string; question: string }[];
}

export type CaseStatus = "waiting" | "running" | "passed" | "failed" | "unjudged" | "inconclusive";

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
  /** Read, but the replies settle it neither way; in neither count. */
  inconclusive: number;
  plan_id: string | null;
  retest_of: string | null;
  condition: CallCondition;
}

export interface Finding {
  kind: string;
  severity: "problem" | "warning" | "unjudged";
  title: string;
  detail: string;
  run_ids: string[];
}

export interface CaseCheck {
  says: string;
  status: "pass" | "fail" | "unclear" | "look";
  decided_by: "rule" | "ai";
  reason: string;
  turn: number | null;
  quote: string | null;
  /** A guess: the bot is only seen from outside. */
  possible_cause: string | null;
  suggestion: string | null;
}

export interface TestCase {
  run_id: string;
  case: string;
  title: string;
  question: string;
  language: string;
  status: CaseStatus;
  reason: string | null;
  severity: "high" | "medium" | "low" | null;
  /** This and the four below: only for a test written for the bot. */
  category: string | null;
  category_name: string | null;
  behaviour_name: string | null;
  situation: string | null;
  checks: CaseCheck[];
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
    previous_condition: CallCondition;
    fixed: string[];
    broken: string[];
    /** Conversations in both tests, word for word. */
    same: number;
    passed_before: number;
    passed_now: number;
    typical_ms_before: number | null;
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
