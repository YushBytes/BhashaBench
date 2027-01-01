import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { StandardTest } from "@/components/bots/standard-test";
import { WriteTests } from "@/components/bots/write-tests";
import { RefreshWhile } from "@/components/ui/interactive";
import { ButtonLink, ErrorState, Page, PageSkeleton, Section, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";
import type { BotIntegration, BotTestSummary, TestPlanSummary } from "@/lib/api/types";
import { formatDate, plural } from "@/lib/format";

export const metadata = { title: "Your bot" };

type Params = Promise<{ botId: string }>;

export default function BotPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Bot params={params} />
    </Suspense>
  );
}

async function Bot({ params }: { params: Params }) {
  const { botId } = await params;
  let loaded;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    const bot = await api.bot(botId, options);
    const [packs, plans, tests] = await Promise.all([
      api.testPacks(options),
      api.plans(bot.id, options),
      api.tests(bot.project_id, { ...options, query: { integration_id: bot.id } }),
    ]);
    loaded = { bot, packs, plans, tests, mayEdit: canEdit(projects.find((p) => p.id === bot.project_id)) };
  } catch (error) {
    signInAgainIfExpired(error);
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="This bot could not be loaded" detail={error.message} />;
  }
  const { bot, packs, plans, tests, mayEdit } = loaded;
  const reply = bot.check_status === "connected" ? bot.last_check?.detail.reply : undefined;

  return (
    <Page
      back={{ href: "/app", label: "My bots" }}
      title={bot.name}
      lead={
        reply ? (
          <>
            Connected. It answered: <q className="break-words">{reply.length > 160 ? `${reply.slice(0, 160)}…` : reply}</q>
          </>
        ) : bot.check_status === "failed" ? (
          "We could not reach this bot last time."
        ) : undefined
      }
      actions={mayEdit ? <ButtonLink href={`/app/bots/connect?bot=${bot.id}`}>Connection</ButtonLink> : null}
    >
      <RefreshWhile active={tests.some((t) => t.status === "running") || plans.some((p) => p.status === "writing")} />
      <About bot={bot} mayEdit={mayEdit} />

      {bot.profile ? (
        <Section title="Tests written for this bot">
          {plans.length > 0 ? <Plans plans={plans} /> : null}
          {mayEdit ? (
            <div className={plans.length > 0 ? "mt-6" : undefined}>
              <WriteTests botId={bot.id} languages={bot.profile.languages} />
            </div>
          ) : null}
        </Section>
      ) : null}

      {tests.length > 0 ? (
        <Section title="Results">
          <Results tests={tests} />
        </Section>
      ) : null}

      {mayEdit ? (
        <Section title="Standard test">
          <p className="mb-4 max-w-prose text-[15px] leading-relaxed text-text-2">
            The same ready-made conversations for every bot. Use it to compare bots, or for bots that book, take complaints or collect
            enquiries.
          </p>
          <StandardTest botId={bot.id} packs={packs} voice={bot.protocol === "ws_voice"} />
        </Section>
      ) : null}
    </Page>
  );
}

function About({ bot, mayEdit }: { bot: BotIntegration; mayEdit: boolean }) {
  const { profile } = bot;
  if (!profile) {
    return (
      <section>
        <h2 className="text-[18px] font-semibold tracking-[-0.01em]">Next, tell us what your bot does</h2>
        <p className="mt-1.5 max-w-prose text-[15px] leading-relaxed text-text-2">
          Describe it in your own words. We write tests that fit it, and you check them before they run.
        </p>
        {mayEdit ? (
          <ButtonLink tone="primary" href={`/app/bots/${bot.id}/profile`} className="mt-4">
            Describe my bot
          </ButtonLink>
        ) : null}
      </section>
    );
  }
  const knows = [
    profile.tasks.length > 0 ? plural(profile.tasks.length, "task") : null,
    bot.facts.length > 0 ? plural(bot.facts.length, "fact") : null,
    profile.rules.length > 0 ? plural(profile.rules.length, "rule") : null,
    profile.never.length > 0 ? `${plural(profile.never.length, "thing")} it must never do` : null,
  ].filter(Boolean);
  return (
    <section>
      <h2 className="text-[18px] font-semibold tracking-[-0.01em]">What it does</h2>
      <p className="mt-1.5 max-w-prose break-words text-[15px] leading-relaxed text-text-2">{profile.purpose}</p>
      <p className="mt-1 text-[15px] text-text-3">
        {knows.length > 0 ? `${knows.join(", ")}. ` : null}
        {mayEdit ? (
          <Link href={`/app/bots/${bot.id}/profile`} className={linkClass}>
            Read or change
          </Link>
        ) : null}
      </p>
    </section>
  );
}

function Plans({ plans }: { plans: TestPlanSummary[] }) {
  return (
    <ul className="divide-y divide-line border-y border-line text-[15px]">
      {plans.map((plan) => (
        <li key={plan.id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-3">
          <Link href={`/app/test-sets/${plan.id}`} className={linkClass}>
            {plan.name}
          </Link>
          <span className="text-text-3">
            {plan.status === "writing"
              ? `Writing, ${plan.total} of ${plan.asked_for} done, `
              : plan.status === "failed"
                ? "Could not be written, "
                : plan.name === plural(plan.total, "test")
                  ? ""
                  : `${plural(plan.total, "test")}, `}
            {formatDate(plan.created_at)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Results({ tests }: { tests: BotTestSummary[] }) {
  return (
    <ul className="divide-y divide-line border-y border-line text-[15px]">
      {tests.map((test) => (
        <li key={test.id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-3">
          <Link href={`/app/tests/${test.id}`} className={linkClass}>
            {test.pack_name}, {formatDate(test.created_at)}
          </Link>
          <span className="text-text-2">
            {test.status === "running"
              ? "Testing now"
              : `${test.status === "cancelled" ? "Stopped early, " : ""}${test.passed} of ${plural(test.passed + test.failed, "conversation")} passed`}
          </span>
        </li>
      ))}
    </ul>
  );
}
