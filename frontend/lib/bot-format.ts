/**
 * Works out how a bot takes messages from one example message and one example
 * reply. Everything here is a suggestion shown to the visitor, who can change
 * it; the server checks the result again (`pipeline/bots/message_format.py`).
 */

import type { MessageFormat } from "./api/types";

export type Path = (string | number)[];
export interface JsonField {
  path: Path;
  value: string | number | null;
}

/** What the visitor typed and chose. A choice is a path as JSON text; `null`
 *  means they have not chosen, so our suggestion stands. `""` is "none". */
export interface FormatDraft {
  example: string;
  reply: string;
  message: string | null;
  answer: string | null;
  session: string | null;
  replySession: string | null;
  keyIn: MessageFormat["key_in"];
  keyHeader: string;
}

export interface ReadFormat {
  messageFields: JsonField[];
  replyFields: JsonField[];
  sessionFields: JsonField[];
  replySessionFields: JsonField[];
  message: Path | null;
  answer: Path | null;
  session: Path | null;
  replySession: Path | null;
  /** The bot is told nothing about earlier messages. */
  forgets: boolean;
  /** The example names a language, which we cannot vary per conversation. */
  fixedLanguage: boolean;
  /** The reply holds several texts and none has a name we know. */
  unsure: boolean;
  problems: { example?: string; reply?: string; keyHeader?: string };
  /** `null` while anything is missing. */
  format: MessageFormat | null;
}

const MESSAGE_NAMES = ["message", "text", "query", "question", "prompt", "input", "utterance", "content", "msg", "body"];
const REPLY_NAMES = ["reply", "response", "answer", "text", "output", "content", "message", "generated_text", "result"];
const SESSION = [/^(session|conversation|thread|chat|dialog(ue)?)([_-]?(id|key))?$/i, /^(sender|user|from|contact)([_-]?id)?$/i];
const LANGUAGE = /^(lang|language|locale)([_-]?code)?$/i;
const NOT_JSON = 'This is not complete JSON. It should look like {"message": "Hello"}.';
const MAX_FIELDS = 100;

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const hasRole = (v: unknown) => isObject(v) && typeof v.role === "string";
const nameOf = (path: Path) => String([...path].reverse().find((p) => typeof p === "string") ?? "");

/** Every value in `root`, with the way to it. In a reply a list is one answer
 *  in several parts, so one part stands for all: the first, or the last when
 *  the list is the conversation so far. */
export function fieldsOf(root: unknown, { reply = false } = {}): JsonField[] {
  const found: JsonField[] = [];
  const walk = (value: unknown, path: Path) => {
    if (found.length >= MAX_FIELDS || path.length > 20) return;
    if (value === null || typeof value === "string" || typeof value === "number") found.push({ path, value });
    else if (Array.isArray(value)) {
      const only = value.every(hasRole) ? value.length - 1 : 0;
      value.forEach((item, i) => (!reply || i === only ? walk(item, [...path, i]) : undefined));
    } else if (isObject(value)) for (const [key, item] of Object.entries(value)) walk(item, [...path, key]);
  };
  walk(root, []);
  return found;
}

/** The best-named field; the last one when several share the name. */
function byName(fields: JsonField[], names: string[]): Path | null {
  for (const name of names) {
    const hit = fields.findLast((f) => nameOf(f.path).toLowerCase().replace(/^(bot|user)[_-]?/, "") === name);
    if (hit) return hit.path;
  }
  return null;
}

function sessionIn(fields: JsonField[]): Path | null {
  for (const pattern of SESSION) {
    const hit = fields.find((f) => pattern.test(nameOf(f.path)));
    if (hit) return hit.path;
  }
  return null;
}

/** "data, reply": the names on the way to a value. */
export function fieldLabel({ path, value }: JsonField): string {
  const names = path.filter((p) => typeof p === "string").join(" › ") || "The whole reply";
  const shown = value === null ? "empty" : `“${String(value).slice(0, 40)}${String(value).length > 40 ? "…" : ""}”`;
  return `${names}: ${shown}`;
}

function parse(text: string): { value?: unknown; failed: boolean } {
  try {
    return { value: JSON.parse(text), failed: false };
  } catch {
    return { failed: true };
  }
}

function choose(choice: string | null, fields: JsonField[], suggestion: Path | null): Path | null {
  if (choice === null) return suggestion;
  // A choice made for an earlier example may no longer exist in this one.
  return fields.find((f) => JSON.stringify(f.path) === choice)?.path ?? (choice === "" ? null : suggestion);
}

/** Whether the message sits in a list of messages with roles, which carries
 *  the whole conversation each time. */
function sendsHistory(example: unknown, message: Path): boolean {
  let value = example;
  for (const part of message) {
    value = (value as Record<string | number, unknown>)[part];
    if (typeof part === "number" && hasRole(value)) return true;
  }
  return false;
}

export function readFormat(draft: FormatDraft, saved?: MessageFormat | null): ReadFormat {
  const problems: ReadFormat["problems"] = {};
  const example = parse(draft.example);
  if (!draft.example.trim()) problems.example = "Paste one message your bot accepts.";
  else if (example.failed || !isObject(example.value)) problems.example = NOT_JSON;
  const body = problems.example ? {} : (example.value as Record<string, unknown>);
  const all = fieldsOf(body);
  const messageFields = all.filter((f) => typeof f.value === "string");
  const suggestedSession = sessionIn(all);
  const message = choose(
    draft.message,
    messageFields,
    byName(messageFields, MESSAGE_NAMES) ??
      messageFields.find((f) => JSON.stringify(f.path) !== JSON.stringify(suggestedSession))?.path ??
      null,
  );
  if (!problems.example && !message) problems.example = "There is no text in this message for us to replace.";
  const sessionFields = all.filter((f) => JSON.stringify(f.path) !== JSON.stringify(message));
  const session = choose(draft.session, sessionFields, sessionIn(sessionFields));

  // A saved bot keeps where its reply is; the example reply is not stored.
  const keeps = saved && !draft.reply.trim() ? saved : null;
  const reply = parse(draft.reply);
  if (!keeps && !draft.reply.trim()) problems.reply = "Paste one reply your bot sends back.";
  else if (!keeps && reply.failed) problems.reply = NOT_JSON;
  const answered = keeps || problems.reply ? [] : fieldsOf(reply.value, { reply: true });
  const replyFields = answered.filter((f) => typeof f.value === "string");
  const named = byName(replyFields, REPLY_NAMES);
  const answer = keeps ? keeps.reply_path : choose(draft.answer, replyFields, named ?? replyFields[0]?.path ?? null);
  if (!problems.reply && !answer) problems.reply = "There is no text in this reply.";
  const replySessionFields = session ? answered.filter((f) => JSON.stringify(f.path) !== JSON.stringify(answer)) : [];
  const replySession = !session
    ? null
    : keeps
      ? keeps.reply_session_path
      : choose(draft.replySession, replySessionFields, sessionIn(replySessionFields));

  const header = draft.keyHeader.trim();
  if (draft.keyIn === "header" && !header) problems.keyHeader = "Enter the header's name, for example X-API-Key.";

  return {
    messageFields,
    replyFields,
    sessionFields,
    replySessionFields,
    message,
    answer,
    session,
    replySession,
    forgets: Boolean(message && !session && !sendsHistory(body, message)),
    fixedLanguage: all.some((f) => LANGUAGE.test(nameOf(f.path))),
    unsure: draft.answer === null && named === null && replyFields.length > 1,
    problems,
    format:
      Object.keys(problems).length > 0 || !message || !answer
        ? null
        : {
            example: body,
            message_path: message,
            reply_path: answer,
            session_path: session,
            reply_session_path: replySession,
            key_in: draft.keyIn,
            key_header: draft.keyIn === "header" ? header : null,
          },
  };
}

export function draftOf(saved?: MessageFormat | null): FormatDraft {
  const chosen = (path: Path | null | undefined) => (saved ? JSON.stringify(path ?? "").replace(/^""$/, "") : null);
  return {
    example: saved ? JSON.stringify(saved.example, null, 2) : "",
    reply: "",
    message: chosen(saved?.message_path),
    answer: null,
    session: chosen(saved?.session_path),
    replySession: null,
    keyIn: saved?.key_in ?? "bearer",
    keyHeader: saved?.key_header ?? "",
  };
}
