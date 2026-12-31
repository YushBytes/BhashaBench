"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormatFields, KeyPlace } from "./format-fields";
import { PasswordInput } from "@/components/auth/password-input";
import { Choice, Field, Input } from "@/components/ui/field";
import { ConfirmAction, failureMessage } from "@/components/ui/interactive";
import { Button, Notice, linkClass } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { BotIntegration } from "@/lib/api/types";
import { GUIDE_URL, keyProblem, linkProblem } from "@/lib/bot";
import { draftOf, readFormat } from "@/lib/bot-format";

type Errors = Partial<Record<"name" | "url" | "token" | "bookingsUrl" | "bookingsKey", string>>;
type Refused = { title: string; detail: string };

const CHECK_FAILED: Record<string, string> = {
  authentication_failed: "Your bot did not accept the key.",
  target_refused: "We cannot use this link. It has to be a public https:// address.",
  unreachable: "Nothing answered at this link.",
  timeout: "Your bot took too long to answer.",
  protocol_error: "Something answered, but we could not read a reply.",
};

/**
 * Connect a bot: save it, send it one message, and open its page once it
 * answers. Saving happens first, so when the bot cannot be reached the
 * details are kept and only the wrong one needs changing.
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
  const [stage, setStage] = useState<"saving" | "calling" | null>(null);
  const [how, setHow] = useState(bot?.protocol ?? "custom");
  const own = how === "custom";
  const voice = how === "ws_voice";
  const [draft, setDraft] = useState(() => draftOf(bot?.message_format));
  const [tried, setTried] = useState<Refused | null>(null);
  const [bookingsUrl, setBookingsUrl] = useState(bot?.bookings_url ?? "");
  const [checked, setChecked] = useState(false);
  const read = readFormat(draft, saved?.message_format);
  const keyless = own && draft.keyIn === "none";
  const change = (part: Partial<typeof draft>) => {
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
    const key = keyless || keeps ? null : keyProblem(token, own ? 1 : undefined);
    if (key) problems.token = key;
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
    if (Object.keys(problems).length > 0 || (own && !read.format)) return;

    setStage("saving");
    try {
      const settings = {
        protocol: how,
        message_format: own ? read.format : null,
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
      setTried({ title: CHECK_FAILED[last?.outcome ?? ""] ?? "The bot could not be reached.", detail: last?.message ?? "" });
      setStage(null);
    } catch (cause) {
      setError(failureMessage(cause, "Something went wrong. Try again."));
      setStage(null);
    }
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
          <legend className="text-[15px] font-medium">How does your bot take messages?</legend>
          <div className="mt-2 space-y-2">
            <Choice type="radio" name="own" checked={own} onChange={() => setHow("custom")} label="In its own format" />
            <Choice type="radio" name="own" checked={how === "http"} onChange={() => setHow("http")} label="In the BhashaBench format" />
            <Choice type="radio" name="own" checked={voice} onChange={() => setHow("ws_voice")} label="By voice, in the BhashaBench voice format" />
          </div>
          {own ? null : (
            <p className="mt-1.5 text-[14px] leading-relaxed text-text-3">
              For bots built with{" "}
              <a href={GUIDE_URL} target="_blank" rel="noreferrer" className={linkClass}>
                our guide
              </a>
              .{voice ? " We speak to your bot and listen to it. We leave out the conversation that mixes Hindi and English. Hindi works only if its extra speech files are installed." : null}
            </p>
          )}
        </fieldset>
        <Field
          id="url"
          label="Link"
          error={errors.url}
          hint={
            own
              ? "The exact address your bot receives messages at. This is not the link to your website."
              : voice
              ? "Where your bot takes voice conversations. This is not the link to your website."
              : "Where your bot answers messages. This is not the link to your website."
          }
        >
          <Input
            name="url"
            type="url"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            defaultValue={bot?.url}
            placeholder={own ? "https://bot.example.com/chat" : voice ? "wss://bot.example.com/v1/voice" : "https://bot.example.com"}
          />
        </Field>
        {own ? <KeyPlace draft={draft} error={checked ? read.problems.keyHeader : undefined} onChange={change} /> : null}
        {keyless ? null : (
          <Field
            id="token"
            label="Bot API key"
            error={errors.token}
            hint={
              saved?.credential_hint
                ? `Leave this empty to keep the saved key (${saved.credential_hint}).`
                : "The key that lets us talk to your bot. Ask whoever built it. We store it encrypted and never show it again."
            }
          >
            <PasswordInput what="key" name="token" autoComplete="off" spellCheck={false} />
          </Field>
        )}
        {own ? (
          <FormatFields
            draft={draft}
            read={read}
            saved={Boolean(saved?.message_format)}
            showProblems={checked}
            onChange={change}
          />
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

        {error ? <Notice tone="bad">{error}</Notice> : null}

        <div aria-live="polite">
          {tried ? (
            <Notice tone="bad">
              {tried.title}
              {tried.detail ? <span className="mt-1 block break-words text-[14px] text-text-2">{tried.detail}</span> : null}
            </Notice>
          ) : null}
        </div>

        <Button type="submit" tone="primary" disabled={stage !== null} aria-busy={stage !== null}>
          {stage === "saving" ? "Saving…" : stage === "calling" ? "Calling your bot…" : "Save and check the connection"}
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
