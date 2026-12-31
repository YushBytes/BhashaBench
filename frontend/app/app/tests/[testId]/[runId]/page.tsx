import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Checks } from "@/components/tests/checks";
import { DigDeeper } from "@/components/tests/dig-deeper";
import { Opinion } from "@/components/tests/opinion";
import { CaseBadge } from "@/components/tests/status";
import { Transcript } from "@/components/tests/transcript";
import { RefreshWhile } from "@/components/ui/interactive";
import { ErrorState, Page, PageSkeleton, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";
import { languageName } from "@/lib/format";

export const metadata = { title: "Conversation" };

type Params = Promise<{ testId: string; runId: string }>;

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
      <Checks found={found} />

      {test.voice && (found.status === "passed" || found.status === "failed") ? (
        <div className="mt-6 max-w-prose">
          <p id="recording" className="text-[15px] text-text-2">
            The words below are what we heard. If a word looks wrong, listen to the conversation.
          </p>
          <audio controls preload="none" aria-labelledby="recording" src={`/api/v1/test-runs/${runId}/recording/audio`} className="mt-3 w-full" />
        </div>
      ) : null}

      <Transcript turns={turns} language={found.language} />

      {mayAsk && test.integration_id && found.category && (found.status === "failed" || found.status === "inconclusive") ? (
        <DigDeeper testId={test.id} runId={runId} />
      ) : null}

      {!found.category && (found.status === "passed" || found.status === "failed") ? <Opinion runId={runId} opinion={opinion} mayAsk={mayAsk} /> : null}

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
