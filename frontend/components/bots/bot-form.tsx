"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormatFields, KeyPlace } from "./format-fields";
import { PasswordInput } from "@/components/auth/password-input";
import { Choice, Field, Input, Select } from "@/components/ui/field";
import { ConfirmAction, failureMessage } from "@/components/ui/interactive";
import { Button, Notice, linkClass } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { BotIntegration } from "@/lib/api/types";
import { GUIDE_URL, checkProblem, keyProblem, linkProblem } from "@/lib/bot";
import { type FormatDraft, draftOf, readFormat } from "@/lib/bot-format";

type Errors = Partial<Record<"name" | "url" | "token" | "bookingsUrl" | "bookingsKey", string>>;
type Refused = ReturnType<typeof checkProblem>;
/** Who says how a chatbot takes messages: we find out, its owner does, or it follows our guide. */
type Format = "find" | "describe" | "ours";
const STAGES = {
  looking: "Working out how your bot takes messages…",
  saving: "Saving…",
  calling: "Checking that your bot answers…",
};

/**
 * Connect a bot: find out how it takes messages, save it, send it one message,
 * and open its page once it answers. What we cannot find out for certain is
 * asked for under Advanced settings, with what we did find filled in.
 */
export function BotForm({
  projectId,
  bot,
  mayDelete = false,
}: {
  projectId: string;
  /** Present when changing a saved bot. */
  bot?: BotIntegration;
  mayDelete?: boolean;
}) {
  const router = useRouter();
  const [saved, setSaved] = useState(bot);
  const [errors, setErrors] = useState<Errors>({});
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState<keyof typeof STAGES | null>(null);
  const [voice, setVoice] = useState(bot?.protocol === "ws_voice");
  const [format, setFormat] = useState<Format>(bot?.protocol === "http" ? "ours" : bot?.message_format ? "describe" : "find");
  const [advanced, setAdvanced] = useState(false);
  const own = !voice && format === "describe";
  const finds = !voice && format === "find";
  const [draft, setDraft] = useState(() => draftOf(bot?.message_format));
  const [tried, setTried] = useState<Refused | null>(null);
  const [bookingsUrl, setBookingsUrl] = useState(bot?.bookings_url ?? "");
  const [checked, setChecked] = useState(false);
  const read = readFormat(draft, saved?.message_format);
  const keyless = own && draft.keyIn === "none";
  const change = (part: Partial<FormatDraft>) => {
    setTried(null);
    setDraft((now) => ({ ...now, ...part }));
  };

  async function run(form: HTMLFormElement) {
    const data = new FormData(form);
    const name = String(data.get("name") ?? "").trim();
    const url = String(data.get("url") ?? "").trim();
    const token = String(data.get("token") ?? "").trim();
    const problems: Errors = {};
    if (!name) problems.name = "Give your bot a name.";
    const link = linkProblem(url, voice);
    if (link) problems.url = link;
    const keeps = saved && saved.credential_hint !== "" && !token;
    const key = keyless || (keeps && !finds) || (finds && !token) ? null : keyProblem(token, own || finds ? 1 : undefined);
    if (key) problems.token = key;
    if (finds && keeps) problems.token = "Type the key again, so we can work out the format.";
    const bookingsLink = bookingsUrl.trim();
    const bookingsKey = String(data.get("bookings_token") ?? "").trim();
    const badList = bookingsLink ? linkProblem(bookingsLink) : null;
    if (badList) problems.bookingsUrl = badList;
    const badKey = bookingsKey ? keyProblem(bookingsKey, 1) : null;
    if (badKey) problems.bookingsKey = badKey;
    setErrors(problems);
    setError(null);
    setTried(null);
    setChecked(true);
    if (problems.bookingsUrl || problems.bookingsKey || (own && !read.format)) setAdvanced(true);
    if (Object.keys(problems).length > 0 || (own && !read.format)) return;

    try {
      let message_format = own ? read.format : null;
      if (finds) {
        setStage("looking");
        const found = await api.detectFormat(projectId, { url, token });
        if (found.outcome === "connected") {
          const next = {
            ...draftOf(),
            example: JSON.stringify(found.example, null, 2),
            reply: JSON.stringify(found.reply, null, 2),
            keyIn: found.key_in,
            keyHeader: found.key_header ?? "",
          };
          const guess = readFormat(next);
          if (guess.format && !guess.unsure && !guess.forgets) message_format = guess.format;
          else ask(next, guess.forgets);
        } else {
          setTried(checkProblem(found.outcome, found.message, url));
          if (found.outcome === "unknown_format") {
            setFormat("describe");
            setChecked(false);
            setDraft((now) => ({ ...now, keyIn: token ? now.keyIn : "none" }));
            setAdvanced(true);
          }
        }
        if (!message_format) {
          setStage(null);
          return;
        }
      }
      setStage("saving");
      const settings = {
        protocol: voice ? ("ws_voice" as const) : format === "ours" ? ("http" as const) : ("custom" as const),
        message_format,
        bookings_url: bookingsLink,
        ...(bookingsKey ? { bookings_token: bookingsKey } : {}),
      };
      const kept = saved
        ? await api.updateBot(saved.id, { name, url, ...settings, ...(token && !keyless ? { token } : {}) })
        : await api.createBot(projectId, { name, url, ...settings, token: keyless ? "" : token, default_language: "en-IN" });
      setSaved(kept);
      setStage("calling");
      const { ok, integration } = await api.checkBot(kept.id);
      if (ok) {
        router.push(`/app/bots/${kept.id}`);
        return;
      }
      const last = integration.last_check;
      setTried(checkProblem(last?.outcome, last?.message ?? "", url));
      setStage(null);
    } catch (cause) {
      setError(failureMessage(cause, "Something went wrong. Try again."));
      setStage(null);
    }
  }

  /** The bot answered, but one thing is for its owner to say. */
  function ask(next: FormatDraft, forgets: boolean) {
    setDraft(next);
    setFormat("describe");
    setAdvanced(true);
    setTried(
      forgets
        ? {
            title: "Your bot answered, but it gave no conversation ID.",
            help: "It may forget what was said before. If it needs an ID, add that field to the example message above. If not, connect as it is.",
            detail: "",
          }
        : { title: "Your bot answered. Tell us which part of its reply the customer sees.", help: "Choose it above, then connect.", detail: "" },
    );
  }

  return (
    <>
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void run(event.currentTarget);
        }}
        className="max-w-lg space-y-6"
      >
        <Field id="name" label="Name" error={errors.name}>
          <Input name="name" maxLength={120} autoComplete="off" defaultValue={bot?.name} placeholder="City Clinic bot" />
        </Field>
        <fieldset>
          <legend className="text-[15px] font-medium">What kind of bot is it?</legend>
          <div className="mt-2 space-y-2">
            <Choice type="radio" name="kind" checked={!voice} onChange={() => setVoice(false)} label="Chatbot, it answers typed messages" />
            <Choice type="radio" name="kind" checked={voice} onChange={() => setVoice(true)} label="Voice bot, it listens and speaks" />
          </div>
          {voice ? (
            <p className="mt-1.5 text-[14px] leading-relaxed text-text-3">
              For bots built with{" "}
              <a href={GUIDE_URL} target="_blank" rel="noreferrer" className={linkClass}>
                our guide
              </a>
              . We speak to your bot and listen to it. We leave out the conversation that mixes Hindi and English. Hindi works only if
              its extra speech files are installed.
            </p>
          ) : null}
        </fieldset>
        <Field
          id="url"
          label="Link"
          error={errors.url}
          hint={
            voice
              ? "Where your bot takes voice conversations. This is not the link to your website."
              : "The address your bot receives messages at. This is not the link to your website."
          }
        >
          <Input
            name="url"
            type="url"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            defaultValue={bot?.url}
            placeholder={voice ? "wss://bot.example.com/v1/voice" : "https://bot.example.com/chat"}
          />
        </Field>
        {keyless ? null : (
          <Field
            id="token"
            label={finds ? "API key, if your bot needs one" : "Bot API key"}
            error={errors.token}
            hint={
              saved?.credential_hint && !finds
                ? `Leave this empty to keep the saved key (${saved.credential_hint}).`
                : "The key that lets us talk to your bot. We store it encrypted and never show it again."
            }
          >
            <PasswordInput what="key" name="token" autoComplete="off" spellCheck={false} />
          </Field>
        )}

        <details open={advanced} onToggle={(e) => setAdvanced(e.currentTarget.open)} className="border-y border-line py-3">
          <summary className="cursor-pointer text-[15px] font-medium">Advanced settings</summary>
          <div className="mt-5 space-y-6 pb-3">
            {voice ? null : (
              <Field
                id="format"
                label="How does your bot take messages?"
                hint={
                  finds
                    ? "We send your bot a few short messages in the common formats and use the one it answers."
                    : format === "ours"
                      ? "For bots built with our connection guide."
                      : undefined
                }
              >
                <Select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
                  <option value="find">Work it out for me</option>
                  <option value="describe">I will paste an example</option>
                  <option value="ours">In the BhashaBench format</option>
                </Select>
              </Field>
            )}
            {own ? (
              <>
                <KeyPlace draft={draft} error={checked ? read.problems.keyHeader : undefined} onChange={change} />
                <FormatFields draft={draft} read={read} saved={Boolean(saved?.message_format)} showProblems={checked} onChange={change} />
              </>
            ) : null}
            <Field
              id="bookings-url"
              label="Link to your booking list (optional)"
              error={errors.bookingsUrl}
              hint="For bots that take bookings. An address that returns your bookings as JSON. We read it before and after each booking conversation to see whether the booking was really saved. We never keep what is in it. Use a test copy if you can."
            >
              <Input
                type="url"
                inputMode="url"
                autoComplete="off"
                spellCheck={false}
                value={bookingsUrl}
                onChange={(e) => setBookingsUrl(e.target.value)}
                placeholder="https://bot.example.com/bookings"
              />
            </Field>
            {bookingsUrl.trim() ? (
              <Field
                id="bookings-token"
                label="Booking list key (optional)"
                error={errors.bookingsKey}
                hint={
                  saved?.bookings_credential_hint
                    ? `Leave this empty to keep the saved key (${saved.bookings_credential_hint}).`
                    : "Only if the list needs one. We send it as a bearer token and store it encrypted."
                }
              >
                <PasswordInput what="booking list key" name="bookings_token" autoComplete="off" spellCheck={false} />
              </Field>
            ) : null}
          </div>
        </details>

        {error ? <Notice tone="bad">{error}</Notice> : null}

        <div aria-live="polite">
          {tried ? (
            <Notice tone="bad">
              {tried.title}
              {tried.help ? <span className="mt-1 block text-[14px] text-text-2">{tried.help}</span> : null}
              {tried.detail ? <span className="mt-1 block break-words text-[14px] text-text-2">{tried.detail}</span> : null}
            </Notice>
          ) : null}
        </div>

        <Button type="submit" tone="primary" disabled={stage !== null} aria-busy={stage !== null}>
          {stage ? STAGES[stage] : bot ? "Save and check the connection" : "Connect"}
        </Button>
      </form>

      {bot && mayDelete ? (
        <div className="mt-12 max-w-lg border-t border-line pt-6">
          <ConfirmAction
            label="Remove this bot"
            confirmLabel="Remove"
            consequence="We delete its link and key. This cannot be undone."
            onConfirm={async () => {
              try {
                await api.deleteBot(bot.id);
                router.replace("/app");
                router.refresh();
              } catch (cause) {
                setError(failureMessage(cause, "The bot was not removed."));
              }
            }}
          />
        </div>
      ) : null}
    </>
  );
}
