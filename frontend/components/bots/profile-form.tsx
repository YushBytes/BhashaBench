"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { FactFields, factProblem } from "./fact-fields";
import { Choice, Field, Input, TextBox } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { BotFact, BotIntegration, BotProfile, ProfileDraft } from "@/lib/api/types";
import { languageName } from "@/lib/format";

const LANGUAGES = ["en-IN", "hi-IN"];
const POLL_MS = 2000;
const EMPTY: BotProfile = {
  purpose: "",
  tasks: [],
  rules: [],
  never: [],
  details: [],
  languages: ["en-IN"],
  stays_on_topic: true,
};

/**
 * The owner describes the bot, the AI sorts it into a form, and the owner
 * corrects and saves it. Nothing the AI wrote is used before that.
 */
export function ProfileForm({ bot, draft: initial }: { bot: BotIntegration; draft: ProfileDraft }) {
  const [draft, setDraft] = useState(initial);
  const [description, setDescription] = useState(initial.description);
  const [byHand, setByHand] = useState(bot.profile !== null);
  const [error, setError] = useState<string | null>(null);
  const reading = draft.status === "reading";

  useEffect(() => {
    if (!reading) return;
    let gone = false;
    const timer = setInterval(async () => {
      try {
        const next = await api.profileDraft(bot.id);
        if (!gone) setDraft(next);
      } catch (cause) {
        if (!gone) setError(failureMessage(cause, "The progress could not be read."));
      }
    }, POLL_MS);
    return () => {
      gone = true;
      clearInterval(timer);
    };
  }, [reading, bot.id]);

  async function read() {
    if (description.trim().length < 20) {
      setError("Write at least one full sentence about your bot.");
      return;
    }
    setError(null);
    try {
      setDraft(await api.draftProfile(bot.id, description.trim()));
      setByHand(false);
    } catch (cause) {
      setError(failureMessage(cause, "The description could not be read."));
    }
  }

  // What was saved wins until the owner asks for a new reading.
  const proposal = !byHand && draft.status === "done" ? draft : null;
  const show = byHand || proposal;
  return (
    <div className="max-w-xl">
      {draft.status === "off" ? (
        <Notice tone="warn">This server has no AI switched on, so please fill in the form yourself.</Notice>
      ) : (
        <div className="space-y-4">
          <Field
            id="description"
            label="Describe your bot"
            hint="What it does, what it needs to ask, facts it must know, and what it must never do. You can paste FAQs or policies. Leave out real customers' details."
          >
            <TextBox
              rows={8}
              maxLength={6000}
              disabled={reading}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="This bot books appointments at our clinic. It asks for the patient's name, phone number, day and time. A visit costs 500 rupees. It must never give medical advice."
            />
          </Field>
          <div className="flex flex-wrap gap-3">
            <Button tone={show ? "secondary" : "primary"} disabled={reading} aria-busy={reading} onClick={() => void read()}>
              {reading ? "Reading…" : show ? "Read it again" : "Read my description"}
            </Button>
            {show || reading ? null : <Button onClick={() => setByHand(true)}>Fill in the form myself</Button>}
          </div>
        </div>
      )}
      <div aria-live="polite" className="mt-4 space-y-3">
        {reading ? (
          <p className="text-[15px] text-text-2">The AI on this computer is sorting your description into a form. This takes about a minute.</p>
        ) : null}
        {draft.status === "failed" ? <Notice tone="bad">{draft.problem ?? "The AI did not answer."} You can try again or fill in the form yourself.</Notice> : null}
        {error ? <Notice tone="bad">{error}</Notice> : null}
      </div>
      {(show || draft.status === "off") && !reading ? (
        <Editor
          key={proposal ? `ai-${draft.description.length}-${JSON.stringify(draft.profile).length}` : "saved"}
          bot={bot}
          profile={proposal?.profile ?? bot.profile ?? EMPTY}
          facts={proposal?.facts ?? bot.facts}
          leftOut={proposal?.left_out ?? []}
          proposed={proposal !== null}
        />
      ) : null}
    </div>
  );
}

const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean);

function Editor({
  bot,
  profile,
  facts: startFacts,
  leftOut,
  proposed,
}: {
  bot: BotIntegration;
  profile: BotProfile;
  facts: BotFact[];
  leftOut: string[];
  proposed: boolean;
}) {
  const router = useRouter();
  const [purpose, setPurpose] = useState(profile.purpose);
  const [tasks, setTasks] = useState(profile.tasks.map((t) => ({ name: t.name, needs: t.needs.join(", ") })));
  const [rules, setRules] = useState(profile.rules.join("\n"));
  const [never, setNever] = useState(profile.never.join("\n"));
  const [details, setDetails] = useState(profile.details);
  const [languages, setLanguages] = useState(profile.languages);
  const [onTopic, setOnTopic] = useState(profile.stays_on_topic);
  const [facts, setFacts] = useState(startFacts);
  const [checked, setChecked] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const halfDetail = details.some((d) => !d.name.trim() !== !d.value.trim());
  const factsBad = facts.some((_, i) => factProblem(facts, i));

  async function save() {
    setChecked(true);
    setError(null);
    if (purpose.trim().length < 3 || languages.length === 0 || halfDetail || factsBad) {
      setError("Some answers above need a fix before we can save.");
      return;
    }
    setSaving(true);
    try {
      await api.updateBot(bot.id, {
        facts,
        profile: {
          purpose: purpose.trim(),
          tasks: tasks
            .filter((t) => t.name.trim())
            .map((t) => ({ name: t.name.trim(), needs: t.needs.split(",").map((n) => n.trim()).filter(Boolean) })),
          rules: lines(rules),
          never: lines(never),
          details: details.filter((d) => d.name.trim()),
          languages,
          stays_on_topic: onTopic,
        },
      });
      router.push(`/app/bots/${bot.id}`);
      router.refresh();
    } catch (cause) {
      setError(failureMessage(cause, "This was not saved."));
      setSaving(false);
    }
  }

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
      className="mt-10 space-y-8 border-t border-line pt-8"
    >
      <div>
        <h2 className="text-[18px] font-semibold tracking-[-0.01em]">{proposed ? "Check what the AI understood" : "What your bot does"}</h2>
        <p className="mt-1.5 text-[15px] leading-relaxed text-text-2">
          We write tests only from what is here, so correct anything that is wrong or missing.
        </p>
        {leftOut.length > 0 ? (
          <div className="mt-3">
            <Notice tone="warn">
              The AI added things you did not write, so we left them out: {leftOut.join("; ")}. Add them below if they are true.
            </Notice>
          </div>
        ) : null}
      </div>

      <Field id="purpose" label="What is it for?" error={checked && purpose.trim().length < 3 ? "Say what your bot is for." : null}>
        <Input maxLength={300} autoComplete="off" value={purpose} onChange={(e) => setPurpose(e.target.value)} />
      </Field>

      <Rows
        title="What can a customer get done?"
        hint="For each one, list the details the bot has to ask for, with commas between them."
        add="Add a task"
        one="task"
        rows={tasks}
        max={12}
        empty={{ name: "", needs: "" }}
        onChange={setTasks}
        first={{ key: "name", label: "Task", placeholder: "book an appointment", max: 200 }}
        second={{ key: "needs", label: "It asks for", placeholder: "name, phone number, day, time", max: 400 }}
      />

      <FactFields facts={facts} showProblems={checked} onChange={setFacts} />

      <Field id="rules" label="Rules it follows (optional)" hint="One on each line. Example: Returns are accepted only within 7 days.">
        <TextBox rows={3} value={rules} onChange={(e) => setRules(e.target.value)} />
      </Field>
      <Field id="never" label="What must it never do? (optional)" hint="One on each line, starting with a verb. Example: give medical advice">
        <TextBox rows={3} value={never} onChange={(e) => setNever(e.target.value)} />
      </Field>
      <Choice
        type="checkbox"
        checked={onTopic}
        onChange={(e) => setOnTopic(e.target.checked)}
        label="It should turn down requests that are not its business"
      />

      <Rows
        title="Details our test customers can use (optional)"
        hint="Our customers have an invented name and phone number. If your bot needs something else, such as an order number, add one from your test data. Never use a real customer's."
        problem={checked && halfDetail ? "Each detail needs a name and a value." : null}
        add="Add a detail"
        one="detail"
        rows={details}
        max={10}
        empty={{ name: "", value: "" }}
        onChange={setDetails}
        first={{ key: "name", label: "Detail", placeholder: "order number", max: 60 }}
        second={{ key: "value", label: "Value", placeholder: "AB-1234", max: 120 }}
      />

      <fieldset>
        <legend className="text-[15px] font-medium">Which languages does it speak?</legend>
        <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2">
          {LANGUAGES.map((tag) => (
            <Choice
              key={tag}
              type="checkbox"
              checked={languages.includes(tag)}
              onChange={(e) => setLanguages(LANGUAGES.filter((l) => (l === tag ? e.target.checked : languages.includes(l))))}
              label={languageName(tag)}
            />
          ))}
        </div>
        {checked && languages.length === 0 ? (
          <p className="mt-1.5 text-[14px] font-medium text-bad">Choose at least one language.</p>
        ) : null}
      </fieldset>

      {error ? <Notice tone="bad">{error}</Notice> : null}
      <Button type="submit" tone="primary" disabled={saving} aria-busy={saving}>
        {saving ? "Saving…" : "This is right, save it"}
      </Button>
    </form>
  );
}

type Column<Row> = { key: keyof Row & string; label: string; placeholder: string; max: number };

/** Pairs of short answers: a task and what it needs, a detail and its value. */
function Rows<Row extends Record<string, string>>({
  title,
  hint,
  problem,
  add,
  one,
  rows,
  max,
  empty,
  first,
  second,
  onChange,
}: {
  title: string;
  hint: string;
  problem?: string | null;
  add: string;
  one: string;
  rows: Row[];
  max: number;
  empty: Row;
  first: Column<Row>;
  second: Column<Row>;
  onChange: (rows: Row[]) => void;
}) {
  return (
    <fieldset>
      <legend className="text-[15px] font-medium">{title}</legend>
      <p className="mt-1.5 text-[14px] leading-relaxed text-text-3">{hint}</p>
      {rows.map((row, index) => (
        <div key={index} role="group" aria-label={`${one} ${index + 1}`} className="mt-4 border-t border-line pt-4">
          <div className="grid gap-3 sm:grid-cols-2">
            {[first, second].map((column) => (
              <Field key={column.key} id={`${one}-${column.key}-${index}`} label={column.label}>
                <Input
                  maxLength={column.max}
                  autoComplete="off"
                  value={row[column.key]}
                  placeholder={column.placeholder}
                  onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, [column.key]: e.target.value } : r)))}
                />
              </Field>
            ))}
          </div>
          <Button className="mt-3" aria-label={`Remove ${one} ${index + 1}`} onClick={() => onChange(rows.filter((_, i) => i !== index))}>
            Remove
          </Button>
        </div>
      ))}
      {problem ? <p className="mt-1.5 text-[14px] font-medium text-bad">{problem}</p> : null}
      {rows.length < max ? (
        <Button className="mt-4" onClick={() => onChange([...rows, empty])}>
          {add}
        </Button>
      ) : null}
    </fieldset>
  );
}
