"use client";

import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { Notice } from "@/components/ui/primitives";
import { type FormatDraft, type JsonField, type Path, type ReadFormat, fieldLabel } from "@/lib/bot-format";
import type { MessageFormat } from "@/lib/api/types";

/** One example message, one example reply, and which part is which. */
export function FormatFields({
  draft,
  read,
  saved,
  showProblems,
  onChange,
}: {
  draft: FormatDraft;
  read: ReadFormat;
  saved: boolean;
  showProblems: boolean;
  onChange: (change: Partial<FormatDraft>) => void;
}) {
  const problems = showProblems ? read.problems : {};
  return (
    <>
      <Field
        id="example"
        label="A message your bot accepts"
        error={problems.example}
        hint="Paste one real example from your bot's documentation. Leave out any key or password."
      >
        <Textarea
          rows={4}
          spellCheck={false}
          autoComplete="off"
          value={draft.example}
          onChange={(e) => onChange({ example: e.target.value })}
          placeholder={'{"message": "Hello", "session_id": "abc123"}'}
        />
      </Field>
      {read.message ? (
        <>
          <Which
            id="message"
            label="Which part is the customer's message?"
            fields={read.messageFields}
            chosen={read.message}
            onChange={(message) => onChange({ message })}
          />
          {read.sessionFields.length > 0 ? (
            <Which
              id="session"
              label="Which part is the conversation ID?"
              none="It has none"
              fields={read.sessionFields}
              chosen={read.session}
              onChange={(session) => onChange({ session })}
            />
          ) : null}
        </>
      ) : null}
      {read.forgets ? (
        <Notice tone="warn">
          This message has no conversation ID, so your bot may forget what was said before. If it does, most tests will fail.
        </Notice>
      ) : null}
      {read.fixedLanguage ? (
        <Notice tone="warn">
          This message names a language. We send it exactly as you wrote it, so test only that language, or remove it if your bot
          allows that.
        </Notice>
      ) : null}

      <Field
        id="reply"
        label="A reply your bot sends back"
        error={problems.reply}
        hint={saved ? "Leave this empty to keep what you saved." : "Paste the whole reply to that message."}
      >
        <Textarea
          rows={4}
          spellCheck={false}
          autoComplete="off"
          value={draft.reply}
          onChange={(e) => onChange({ reply: e.target.value })}
          placeholder={'{"reply": "Hi, how can I help?", "session_id": "abc123"}'}
        />
      </Field>
      {read.replyFields.length > 0 && read.answer ? (
        <Which
          id="answer"
          label="Which part does the customer see?"
          fields={read.replyFields}
          chosen={read.answer}
          onChange={(answer) => onChange({ answer })}
        />
      ) : null}
      {read.replySessionFields.length > 0 ? (
        <Which
          id="reply-session"
          label="Does the reply give the conversation ID?"
          none="No, make a new ID for each conversation"
          fields={read.replySessionFields}
          chosen={read.replySession}
          onChange={(replySession) => onChange({ replySession })}
        />
      ) : null}
    </>
  );
}

export function KeyPlace({
  draft,
  error,
  onChange,
}: {
  draft: FormatDraft;
  error?: string;
  onChange: (change: Partial<FormatDraft>) => void;
}) {
  return (
    <>
      <Field id="key-in" label="How does your bot take its API key?">
        <Select value={draft.keyIn} onChange={(e) => onChange({ keyIn: e.target.value as MessageFormat["key_in"] })}>
          <option value="bearer">Authorization: Bearer (most common)</option>
          <option value="header">In another header</option>
          <option value="none">It has no key</option>
        </Select>
      </Field>
      {draft.keyIn === "header" ? (
        <Field id="key-header" label="Header name" error={error}>
          <Input
            autoComplete="off"
            spellCheck={false}
            maxLength={100}
            value={draft.keyHeader}
            onChange={(e) => onChange({ keyHeader: e.target.value })}
            placeholder="X-API-Key"
          />
        </Field>
      ) : null}
    </>
  );
}

function Which({
  id,
  label,
  none,
  fields,
  chosen,
  onChange,
}: {
  id: string;
  label: string;
  none?: string;
  fields: JsonField[];
  chosen: Path | null;
  onChange: (value: string) => void;
}) {
  return (
    <Field id={id} label={label}>
      <Select value={chosen ? JSON.stringify(chosen) : ""} onChange={(e) => onChange(e.target.value)}>
        {none ? <option value="">{none}</option> : null}
        {fields.map((field) => (
          <option key={JSON.stringify(field.path)} value={JSON.stringify(field.path)}>
            {fieldLabel(field)}
          </option>
        ))}
      </Select>
    </Field>
  );
}
