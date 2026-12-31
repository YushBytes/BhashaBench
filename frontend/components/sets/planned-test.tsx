"use client";

import { useState } from "react";

import { Field, Input, Select, TextBox } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { PlannedCheck, PlannedTest } from "@/lib/api/types";
import { languageName } from "@/lib/format";

const KINDS: Record<Exclude<PlannedCheck["kind"], "keeps_booking">, string> = {
  must: "The bot has to",
  must_not: "The bot must not",
  states: "The bot gives this answer",
};

/** One test before it runs: what the customer wants and what the bot is judged on. */
export function PlannedTestRow({
  planId,
  test,
  mayEdit,
  onChange,
}: {
  planId: string;
  test: PlannedTest;
  mayEdit: boolean;
  /** `null`: the test was removed. */
  onChange: (next: PlannedTest | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState<"removing" | "rewriting" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(what: "removing" | "rewriting") {
    setBusy(what);
    setError(null);
    try {
      if (what === "removing") {
        await api.removePlanned(planId, test.key);
        onChange(null);
        return;
      }
      onChange(await api.rewritePlanned(planId, test.key));
    } catch (cause) {
      setError(failureMessage(cause, "The test was not changed."));
    }
    setBusy(null);
  }

  const details = Object.entries(test.details);
  return (
    <li>
      <details className="group py-3.5">
        <summary className="flex cursor-pointer flex-wrap items-baseline justify-between gap-x-6 gap-y-0.5 rounded">
          <span className="min-w-0 break-words font-medium group-open:underline group-open:decoration-line-strong group-open:underline-offset-4">
            {test.title}
          </span>
          <span className="text-[14px] text-text-3">
            {languageName(test.language)}, {test.behaviour_name.toLowerCase()}
          </span>
        </summary>
        <div className="mt-3 max-w-prose space-y-4 text-[15px] leading-relaxed">
          {editing ? (
            <Editor
              planId={planId}
              test={test}
              onDone={(next) => {
                setEditing(false);
                if (next) onChange(next);
              }}
            />
          ) : (
            <>
              <Part title="What the customer is told">{test.situation}</Part>
              {details.length > 0 ? (
                <Part title="What the customer can tell the bot">{details.map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`).join(", ")}</Part>
              ) : null}
              <div>
                <h4 className="font-semibold">What the bot is judged on</h4>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-text-2">
                  {test.checks.map((check) => (
                    <li key={check.says}>
                      {check.says} <span className="text-text-3">({check.decided_by === "rule" ? "fixed rule" : "read by the AI"})</span>
                    </li>
                  ))}
                </ul>
              </div>
              <p className="text-[14px] text-text-3">At most {test.max_turns} messages from the customer.</p>
              {mayEdit ? (
                <div className="flex flex-wrap gap-2">
                  <Button disabled={busy !== null} onClick={() => setEditing(true)}>
                    Edit
                  </Button>
                  {test.category !== "fact" ? (
                    <Button disabled={busy !== null} aria-busy={busy === "rewriting"} onClick={() => void act("rewriting")}>
                      {busy === "rewriting" ? "Writing…" : "Write another way"}
                    </Button>
                  ) : null}
                  <Button tone="danger" disabled={busy !== null} onClick={() => void act("removing")}>
                    {busy === "removing" ? "Removing…" : "Remove"}
                  </Button>
                </div>
              ) : null}
            </>
          )}
          {error ? <Notice tone="bad">{error}</Notice> : null}
        </div>
      </details>
    </li>
  );
}

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h4 className="font-semibold">{title}</h4>
      <p className="mt-1 break-words text-text-2">{children}</p>
    </div>
  );
}

function Editor({ planId, test, onDone }: { planId: string; test: PlannedTest; onDone: (next?: PlannedTest) => void }) {
  const [title, setTitle] = useState(test.title);
  const [situation, setSituation] = useState(test.situation);
  const [checks, setChecks] = useState<PlannedCheck[]>(test.checks.map(({ kind, text }) => ({ kind, text })));
  const [details, setDetails] = useState(test.details);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = (part: string) => `${test.key}-${part}`;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      onDone(await api.updatePlanned(planId, test.key, { title, situation, checks, details }));
    } catch (cause) {
      setError(failureMessage(cause, "The test was not saved."));
      setSaving(false);
    }
  }

  return (
    <form
      noValidate
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field id={id("title")} label="Title">
        <Input maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field id={id("situation")} label="What the customer is told" hint="Start with “You”. Do not say how the bot should answer.">
        <TextBox rows={3} maxLength={500} value={situation} onChange={(e) => setSituation(e.target.value)} />
      </Field>
      {Object.entries(details).map(([key, value]) => (
        <Field key={key} id={id(`detail-${key}`)} label={`The customer's ${key.replaceAll("_", " ")}`}>
          <Input maxLength={120} value={value} onChange={(e) => setDetails({ ...details, [key]: e.target.value })} />
        </Field>
      ))}
      <fieldset className="space-y-3">
        <legend className="font-medium">What the bot is judged on</legend>
        {checks.map((check, index) => {
          const change = (part: Partial<PlannedCheck>) => setChecks(checks.map((c, i) => (i === index ? { ...c, ...part } : c)));
          return (
            <div key={index} role="group" aria-label={`Check ${index + 1}`} className="space-y-2 border-t border-line pt-3">
              {check.kind === "keeps_booking" ? (
                <p className="text-text-2">The bot books exactly what the customer asked for.</p>
              ) : (
                <>
                  <Field id={id(`kind-${index}`)} label={`Check ${index + 1}`}>
                    <Select value={check.kind} onChange={(e) => change({ kind: e.target.value as PlannedCheck["kind"] })}>
                      {Object.entries(KINDS).map(([kind, label]) => (
                        <option key={kind} value={kind}>
                          {label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Input
                    aria-label={`Check ${index + 1}, the rest of the sentence`}
                    maxLength={300}
                    value={check.text}
                    onChange={(e) => change({ text: e.target.value })}
                  />
                </>
              )}
              {checks.length > 1 ? (
                <Button aria-label={`Remove check ${index + 1}`} onClick={() => setChecks(checks.filter((_, i) => i !== index))}>
                  Remove
                </Button>
              ) : null}
            </div>
          );
        })}
        {checks.length < 6 ? <Button onClick={() => setChecks([...checks, { kind: "must", text: "" }])}>Add a check</Button> : null}
      </fieldset>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" tone="primary" disabled={saving} aria-busy={saving}>
          {saving ? "Saving…" : "Save this test"}
        </Button>
        <Button disabled={saving} onClick={() => onDone()}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
