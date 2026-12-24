"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { FactFields, factProblem } from "./fact-fields";
import { FormatFields, KeyPlace } from "./format-fields";
import { PasswordInput } from "@/components/auth/password-input";
import { Field, Input } from "@/components/ui/field";
import { ConfirmAction, failureMessage } from "@/components/ui/interactive";
import { Button, Notice, linkClass } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { BotFact, BotIntegration, TestPack } from "@/lib/api/types";
import { GUIDE_URL, VOICE_LANGUAGE, keyProblem, linkProblem } from "@/lib/bot";
import { draftOf, readFormat } from "@/lib/bot-format";
import { languageName } from "@/lib/format";

type Errors = Partial<Record<"name" | "url" | "token" | "languages" | "bookingsUrl" | "bookingsKey", string>>;
type Tried = { ok: true; reply: string } | { ok: false; title: string; detail: string };

const CHECK_FAILED: Record<string, string> = {
  authentication_failed: "Your bot did not accept the key.",
  target_refused: "We cannot use this link. It has to be a public https:// address.",
  unreachable: "Nothing answered at this link.",
  timeout: "Your bot took too long to answer.",
  protocol_error: "Something answered, but we could not read a reply.",
};

/**
 * Connect a bot and test it, in one step. Saving happens first, so when the
 * bot cannot be reached the details are kept and only the wrong one needs
 * changing.
 */
export function BotForm({
  projectId,
  packs,
  lastPack,
  bot,
  languages: chosen,
  mayDelete = false,
}: {
  projectId: string;
  packs: TestPack[];
  /** What this bot was tested with last time. */
  lastPack?: string;
  /** Present when changing a saved bot. */
  bot?: BotIntegration;
  languages?: string[];
  mayDelete?: boolean;
}) {
  const router = useRouter();
  const [saved, setSaved] = useState(bot);
  const [packKey, setPackKey] = useState(lastPack ?? packs[0].key);
  const pack = packs.find((p) => p.key === packKey) ?? packs[0];
  const [errors, setErrors] = useState<Errors>({});
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState<"trying" | "saving" | "calling" | null>(null);
  const [how, setHow] = useState(bot?.protocol ?? "custom");
  const own = how === "custom";
  const voice = how === "ws_voice";
  const [draft, setDraft] = useState(() => draftOf(bot?.message_format));
  const [tried, setTried] = useState<Tried | null>(null);
  const [facts, setFacts] = useState<BotFact[]>(bot?.facts ?? []);
  const [bookingsUrl, setBookingsUrl] = useState(bot?.bookings_url ?? "");
  const [checked, setChecked] = useState(false);
  const read = readFormat(draft, saved?.message_format);
  const keyless = own && draft.keyIn === "none";
  const change = (part: Partial<typeof draft>) => {
    setTried(null);
    setDraft((now) => ({ ...now, ...part }));
  };

  async function run(form: HTMLFormElement, action: "try" | "test") {
    const data = new FormData(form);
    const name = String(data.get("name") ?? "").trim();
    const url = String(data.get("url") ?? "").trim();
    const token = String(data.get("token") ?? "").trim();
    const languages = data.getAll("languages").map(String);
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
    if (languages.length === 0) problems.languages = "Choose at least one language.";
    setErrors(problems);
    setError(null);
    setTried(null);
    setChecked(true);
    if (Object.keys(problems).length > 0 || (own && !read.format) || facts.some((_, i) => factProblem(facts, i))) return;

    setStage(action === "try" ? "trying" : "saving");
    try {
      const settings = {
        protocol: how,
        message_format: own ? read.format : null,
        facts,
        bookings_url: bookingsLink,
        ...(bookingsKey ? { bookings_token: bookingsKey } : {}),
      };
      const kept = saved
        ? await api.updateBot(saved.id, { name, url, ...settings, ...(token && !keyless ? { token } : {}) })
        : await api.createBot(projectId, { name, url, ...settings, token: keyless ? "" : token, default_language: languages[0] });
      setSaved(kept);
      if (action === "try") {
        const { ok, integration } = await api.checkBot(kept.id);
        const last = integration.last_check;
        setTried(
          ok
            ? { ok, reply: last?.detail.reply ?? "" }
            : { ok, title: CHECK_FAILED[last?.outcome ?? ""] ?? "The bot could not be reached.", detail: last?.message ?? "" },
        );
        setStage(null);
        return;
      }
      setStage("calling");
      const test = await api.startTest(kept.id, { pack: pack.key, languages });
      router.push(`/app/tests/${test.id}`);
    } catch (cause) {
      setError(failureMessage(cause, "Something went wrong. Nothing was tested."));
      setStage(null);
    }
  }

  return (
    <>
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void run(event.currentTarget, "test");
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

        {packs.length > 1 ? (
          <fieldset>
            <legend className="text-[15px] font-medium">What does your bot do?</legend>
            <div className="mt-2 space-y-2">
              {packs.map((p) => (
                <Choice
                  key={p.key}
                  type="radio"
                  name="pack"
                  value={p.key}
                  checked={p.key === packKey}
                  onChange={() => setPackKey(p.key)}
                  label={p.name}
                />
              ))}
            </div>
          </fieldset>
        ) : null}

        <fieldset key={voice ? "voice" : "text"} aria-describedby={errors.languages ? "languages-error" : undefined}>
          <legend className="text-[15px] font-medium">Which languages should we use?</legend>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2">
            {pack.languages.map((tag) => (
              <Choice
                key={tag}
                type="checkbox"
                name="languages"
                value={tag}
                defaultChecked={chosen ? chosen.includes(tag) : !voice || tag === VOICE_LANGUAGE}
                label={languageName(tag)}
              />
            ))}
          </div>
          {errors.languages ? (
            <p id="languages-error" className="mt-1.5 text-[14px] font-medium text-bad">
              {errors.languages}
            </p>
          ) : null}
        </fieldset>

        <FactFields facts={facts} showProblems={checked} onChange={setFacts} />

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
          {tried?.ok ? (
            <Notice tone="ok">
              {voice ? "Your bot accepted the connection." : <>Your bot answered: <q className="break-words">{tried.reply}</q></>}
            </Notice>
          ) : tried ? (
            <Notice tone="bad">
              {tried.title}
              {tried.detail ? <span className="mt-1 block break-words text-[14px] text-text-2">{tried.detail}</span> : null}
            </Notice>
          ) : null}
        </div>

        <div className="flex flex-wrap gap-3">
          <Button type="submit" tone="primary" disabled={stage !== null} aria-busy={stage !== null}>
            {stage === "saving" ? "Saving…" : stage === "calling" ? "Calling your bot…" : bot ? "Save and test" : "Test my bot"}
          </Button>
          <Button
            disabled={stage !== null}
            aria-busy={stage === "trying"}
            onClick={(event) => void run(event.currentTarget.form!, "try")}
          >
            {voice ? (stage === "trying" ? "Checking…" : "Check the connection") : stage === "trying" ? "Sending one message…" : "Try it with one message"}
          </Button>
        </div>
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

function Choice({ label, ...rest }: React.ComponentProps<"input"> & { label: string }) {
  return (
    <label className="flex min-h-8 cursor-pointer items-center gap-2.5 text-[15px]">
      <input className="size-[18px] shrink-0" {...rest} />
      {label}
    </label>
  );
}
