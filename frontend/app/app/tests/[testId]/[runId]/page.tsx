import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Opinion } from "@/components/tests/opinion";
import { CaseBadge } from "@/components/tests/status";
import { RefreshWhile } from "@/components/ui/interactive";
import { ErrorState, Page, PageSkeleton, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";
import type { RunTurn } from "@/lib/api/types";
import { languageName } from "@/lib/format";

export const metadata = { title: "Conversation" };

type Params = Promise<{ testId: string; runId: string }>;

/** What a caller's rule says happened just before it, in the reader's words. */
const NOTES: Record<string, string> = {
  "bot.misheard": "The bot did not understand, so the caller said it again.",
  "bot.silent": "The bot's reply was empty, so the caller asked again.",
  "bot.refused": "The bot turned the caller away.",
  "bot.wrong_fact": "The bot got a number wrong, so the caller corrected it.",
  "bot.wrong_day": "The bot booked a day the caller did not ask for, so the caller corrected it.",
  "bot.wrong_time": "The bot booked a time the caller did not ask for, so the caller corrected it.",
  "question.asked_twice": "The bot asked something back or gave no answer, so the caller asked once more.",
  "bot.asked_again": "The caller had already given this.",
};

export default function ConversationPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Conversation params={params} />
    </Suspense>
  );
}

async function Conversation({ params }: { params: Params }) {
  const { testId, runId } = await params;
  let loaded;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    const [test, { turns }, opinion] = await Promise.all([
      api.test(testId, options),
      api.conversation(runId, options),
      api.opinion(runId, options),
    ]);
    loaded = { test, turns, opinion, mayAsk: canEdit(projects.find((p) => p.id === test.project_id)) };
  } catch (error) {
    signInAgainIfExpired(error);
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="This conversation could not be loaded" detail={error.message} />;
  }
  const { test, turns, opinion, mayAsk } = loaded;
  const index = test.cases.findIndex((c) => c.run_id === runId);
  if (index < 0) notFound();
  const found = test.cases[index];
  const next = test.cases[index + 1];

  return (
    <Page
      back={{ href: `/app/tests/${test.id}`, label: `${test.bot_name} results` }}
      title={found.title}
      lead={`${found.question} In ${languageName(found.language)}.`}
    >
      <RefreshWhile active={found.status === "running" || found.status === "waiting"} everyMs={2500} />
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[17px]">
        <CaseBadge status={found.status} />
        {found.reason ? <span>{found.reason}</span> : null}
      </p>

      {turns.length === 0 ? (
        <p className="mt-8 text-[15px] text-text-3">Nothing has been said yet.</p>
      ) : (
        <ol className="mt-6 divide-y divide-line border-y border-line">
          {turns.map((turn) => (
            <Turn key={turn.index} turn={turn} language={found.language} last={turn === turns.at(-1)} />
          ))}
        </ol>
      )}

      {found.status === "passed" || found.status === "failed" ? <Opinion runId={runId} opinion={opinion} mayAsk={mayAsk} /> : null}

      {next ? (
        <p className="mt-8 text-[15px]">
          <Link href={`/app/tests/${test.id}/${next.run_id}`} className={linkClass}>
            Next: {next.title}, {languageName(next.language)}
          </Link>
        </p>
      ) : null}
    </Page>
  );
}

function Turn({ turn, language, last }: { turn: RunTurn; language: string; last: boolean }) {
  const bot = turn.speaker === "bot";
  const rule = turn.rule_ids.find((id) => id in NOTES);
  const gaveUp = last && (rule === "bot.misheard" || rule === "bot.silent");
  const note = gaveUp ? "The caller gave up." : rule && NOTES[rule];
  return (
    <li className="grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[6rem_minmax(0,1fr)]">
      <span className="text-[15px] font-semibold">{bot ? "Your bot" : "Caller"}</span>
      <div className="min-w-0">
        {turn.text === null ? (
          <p className="text-[15px] text-text-3">We could not read this reply. This is our fault, not the bot&apos;s.</p>
        ) : turn.text.trim() === "" ? (
          <p className="text-[15px] font-medium text-bad">Empty reply</p>
        ) : (
          <p lang={language} className={bot ? "break-words text-[16px]" : "break-words text-[16px] text-text-2"}>
            {turn.text}
          </p>
        )}
        {note ? <p className="mt-1 text-[14px] text-warn">{note}</p> : null}
      </div>
    </li>
  );
}
