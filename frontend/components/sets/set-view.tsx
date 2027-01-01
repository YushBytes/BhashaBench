"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { PlannedTestRow } from "./planned-test";
import { StartTest } from "@/components/tests/start-test";
import { ConfirmAction, failureMessage } from "@/components/ui/interactive";
import { Notice, Page, Section, linkClass } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { TestPlan } from "@/lib/api/types";
import { formatDate, plural } from "@/lib/format";

const POLL_MS = 2000;

/** The tests written for a bot, before they run: read, change, remove, run. */
export function SetView({ initial, botName, voice, mayEdit }: { initial: TestPlan; botName: string; voice: boolean; mayEdit: boolean }) {
  const router = useRouter();
  const [plan, setPlan] = useState(initial);
  const [problem, setProblem] = useState<string | null>(null);
  const writing = plan.status === "writing";

  useEffect(() => {
    if (!writing) return;
    let gone = false;
    const timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        const next = await api.plan(plan.id);
        if (gone) return;
        setPlan(next);
        setProblem(null);
      } catch (cause) {
        if (!gone) setProblem(failureMessage(cause, "The progress could not be read."));
      }
    }, POLL_MS);
    return () => {
      gone = true;
      clearInterval(timer);
    };
  }, [writing, plan.id]);

  const groups = [...new Map(plan.tests.map((t) => [t.category, t.category_name])).entries()];
  return (
    <Page
      back={{ href: `/app/bots/${plan.integration_id}`, label: botName }}
      title={plan.name}
      lead={`Written ${formatDate(plan.created_at)}`}
      actions={
        mayEdit && plan.status === "ready" && plan.tests.length > 0 ? (
          <StartTest botId={plan.integration_id} what={{ plan_id: plan.id }} condition={voice ? "clean" : undefined} label={`Run ${plan.tests.length === 1 ? "this test" : `these ${plan.tests.length} tests`}`} />
        ) : null
      }
    >
      <div aria-live="polite" className="space-y-3">
        {writing ? (
          <>
            <p className="text-[22px] font-semibold tracking-[-0.01em]">
              Writing your tests, {plan.tests.length} of {plan.asked_for} done
            </p>
            <progress className="bb-progress" value={plan.tests.length} max={plan.asked_for} aria-label="Tests written" />
            <p className="text-[15px] text-text-3">The AI on this computer writes about ten a minute. You can leave this page.</p>
          </>
        ) : null}
        {plan.problem ? <Notice tone={plan.status === "failed" ? "bad" : "warn"}>{plan.problem}</Notice> : null}
        {problem ? <Notice tone="bad">{problem}</Notice> : null}
        {plan.status === "ready" ? (
          <p className="max-w-prose text-[15px] leading-relaxed text-text-2">
            Open a test to see what the customer is told and what your bot is judged on. Change or remove what does not fit, then run
            them.
          </p>
        ) : null}
        {plan.status === "ready" && plan.needs_details.length > 0 ? (
          <Notice tone="warn">
            Our customers have no {plan.needs_details.join(", no ")}, so those tasks are tested only up to that question.{" "}
            <Link href={`/app/bots/${plan.integration_id}/profile`} className="font-medium underline underline-offset-4">
              Add one from your test data
            </Link>{" "}
            and write new tests to go further.
          </Notice>
        ) : null}
      </div>

      {groups.map(([category, name]) => {
        const tests = plan.tests.filter((t) => t.category === category);
        return (
          <Section key={category} title={`${name} (${tests.length})`}>
            <ul className="divide-y divide-line border-y border-line">
              {tests.map((test) => (
                <PlannedTestRow
                  key={test.key}
                  planId={plan.id}
                  test={test}
                  mayEdit={mayEdit && plan.status === "ready"}
                  onChange={(next) =>
                    setPlan((now) => ({ ...now, tests: now.tests.flatMap((t) => (t.key !== test.key ? [t] : next ? [next] : [])) }))
                  }
                />
              ))}
            </ul>
          </Section>
        );
      })}

      {mayEdit && !writing ? (
        <div className="mt-12 border-t border-line pt-6">
          <ConfirmAction
            label="Delete these tests"
            confirmLabel="Delete"
            consequence={`We delete ${plural(plan.tests.length, "test")}. Results you already have are kept, and can still be repeated.`}
            onConfirm={async () => {
              try {
                await api.deletePlan(plan.id);
                router.replace(`/app/bots/${plan.integration_id}`);
                router.refresh();
              } catch (cause) {
                setProblem(failureMessage(cause, "The tests were not deleted."));
              }
            }}
          />
        </div>
      ) : null}
      {plan.status === "failed" ? (
        <p className="mt-6 text-[15px]">
          <Link href={`/app/bots/${plan.integration_id}`} className={linkClass}>
            Go back and try again
          </Link>
        </p>
      ) : null}
    </Page>
  );
}
