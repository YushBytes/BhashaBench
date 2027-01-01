import Link from "next/link";
import { Suspense } from "react";

import { StartTest } from "@/components/tests/start-test";
import { RefreshWhile } from "@/components/ui/interactive";
import { ButtonLink, ErrorState, Page, PageSkeleton, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";
import type { BotTestSummary } from "@/lib/api/types";
import { again } from "@/lib/bot";
import { formatDate, plural } from "@/lib/format";

export default function BotsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Bots />
    </Suspense>
  );
}

async function Bots() {
  let rows;
  let mayConnect = false;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    mayConnect = projects.some((project) => canEdit(project));
    rows = (
      await Promise.all(
        projects.map(async (project) => {
          const [bots, tests] = await Promise.all([
            api.bots(project.id, options),
            api.tests(project.id, { ...options, query: { latest: true } }),
          ]);
          const latest = new Map(tests.map((t) => [t.integration_id, t]));
          return bots.map((bot) => ({ bot, test: latest.get(bot.id), mayEdit: canEdit(project) }));
        }),
      )
    ).flat();
  } catch (error) {
    signInAgainIfExpired(error);
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="Your bots could not be loaded" detail={error.message} />;
  }

  if (rows.length === 0) {
    return (
      <Page
        title="Test your first bot"
        lead="Connect it, tell us what it does, and we write tests that fit it. Then we talk to it like your customers do and show you what went wrong."
      >
        {mayConnect ? (
          <ButtonLink tone="primary" href="/app/bots/connect">
            Connect a bot
          </ButtonLink>
        ) : (
          <p className="text-[15px] text-text-2">No bots here yet. Your account can read results but not connect bots.</p>
        )}
      </Page>
    );
  }

  return (
    <Page
      title="My bots"
      actions={
        mayConnect ? (
          <ButtonLink tone="primary" href="/app/bots/connect">
            Connect a bot
          </ButtonLink>
        ) : null
      }
    >
      <RefreshWhile active={rows.some((row) => row.test?.status === "running")} />
      <ul className="divide-y divide-line border-y border-line">
        {rows.map(({ bot, test, mayEdit }) => (
          <li key={bot.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-5">
            <div className="min-w-0">
              <h2 className="truncate text-[17px] font-semibold">
                <Link href={`/app/bots/${bot.id}`} className="rounded hover:underline hover:decoration-line-strong hover:underline-offset-4">
                  {bot.name}
                </Link>
              </h2>
              <p className="mt-0.5 text-[15px] text-text-2">
                <LatestResult test={test} />
              </p>
              <p className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-[15px]">
                {test ? (
                  <Link href={`/app/tests/${test.id}`} className={linkClass} aria-label={`See results for ${bot.name}`}>
                    See results
                  </Link>
                ) : null}
                <Link href={`/app/bots/${bot.id}`} className={linkClass} aria-label={`Open ${bot.name}`}>
                  Open
                </Link>
              </p>
            </div>
            {!mayEdit || test?.status === "running" ? null : test ? (
              <StartTest botId={bot.id} what={again(test)} tone="secondary" />
            ) : (
              <ButtonLink href={`/app/bots/${bot.id}`}>Test my bot</ButtonLink>
            )}
          </li>
        ))}
      </ul>
    </Page>
  );
}

function LatestResult({ test }: { test: BotTestSummary | undefined }) {
  if (!test) return "Not tested yet";
  const judged = test.passed + test.failed;
  if (test.status === "running") {
    return `Testing now, ${judged + test.unjudged + test.inconclusive} of ${test.total} conversations done`;
  }
  const result =
    judged === 0
      ? "No conversation could be judged"
      : test.failed === 0
        ? `Passed all ${plural(judged, "conversation")}`
        : `Failed ${test.failed} of ${plural(judged, "conversation")}`;
  return (
    <>
      <span className={test.failed > 0 ? "font-medium text-bad" : judged > 0 ? "font-medium text-ok" : undefined}>{result}</span>
      <span className="text-text-3">, {formatDate(test.created_at)}</span>
    </>
  );
}
