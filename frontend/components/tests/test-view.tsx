"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { CaseTable } from "./case-table";
import { TestAgain } from "./test-again";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice, Page, Section, linkClass } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { BotTest, Finding } from "@/lib/api/types";
import { formatDate, formatDuration, languageName, plural } from "@/lib/format";

const POLL_MS = 2000;

/**
 * One test: what it is doing while it runs, and what it found. Polls the API
 * itself rather than re-rendering the page, so following a test costs one
 * small request at a time.
 */
export function TestView({
  initial,
  mayEdit,
  demo = false,
}: {
  initial: BotTest;
  mayEdit: boolean;
  /** The recorded result at `/demo`: finished, so it calls nothing. */
  demo?: boolean;
}) {
  const router = useRouter();
  const [test, setTest] = useState(initial);
  const [problem, setProblem] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const running = test.status === "running";

  useEffect(() => {
    if (!running) return;
    let gone = false;
    const timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        const next = await api.test(test.id);
        if (gone) return;
        setTest(next);
        setProblem(null);
        if (next.status !== "running") router.refresh(); // the list of earlier tests
      } catch (cause) {
        if (!gone) setProblem(failureMessage(cause, "The progress could not be read."));
      }
    }, POLL_MS);
    return () => {
      gone = true;
      clearInterval(timer);
    };
  }, [running, test.id, router]);

  const done = test.passed + test.failed + test.unjudged;
  const href = (runId: string) => (demo ? `/demo/${runId}` : `/app/tests/${test.id}/${runId}`);
  const problems = test.findings.filter((f) => f.severity === "problem");
  const others = test.findings.filter((f) => f.severity !== "problem");

  return (
    <Page
      back={demo ? { href: "/", label: "Home" } : { href: "/app", label: "My bots" }}
      title={test.bot_name}
      lead={`${test.pack_name} test in ${test.languages.map(languageName).join(" and ")}, ${formatDate(test.created_at)}`}
      actions={
        !mayEdit ? null : running ? (
          <Button
            disabled={stopping}
            onClick={async () => {
              setStopping(true);
              try {
                setTest(await api.stopTest(test.id));
                router.refresh();
              } catch (cause) {
                setProblem(failureMessage(cause, "The test was not stopped."));
              }
              setStopping(false);
            }}
          >
            {stopping ? "Stopping…" : "Stop test"}
          </Button>
        ) : test.integration_id ? (
          <TestAgain botId={test.integration_id} pack={test.pack} languages={test.languages} />
        ) : null
      }
    >
      <div aria-live="polite">
        {running ? (
          <>
            <p className="text-[22px] font-semibold tracking-[-0.01em]">
              {test.cases.length > 0 && test.cases.every((c) => c.status === "waiting")
                ? "Waiting for our turn. This starts by itself."
                : `Talking to your bot, ${done} of ${test.total} conversations done`}
            </p>
            <progress className="bb-progress mt-3" value={done} max={test.total || 1} aria-label="Conversations done" />
            <p className="mt-3 text-[15px] text-text-3">You can leave this page. The test carries on by itself.</p>
          </>
        ) : (
          <Outcome test={test} />
        )}
      </div>
      {problem ? (
        <div className="mt-4">
          <Notice tone="bad">{problem}</Notice>
        </div>
      ) : null}

      {problems.length > 0 ? (
        <Section title="What went wrong">
          <Findings test={test} findings={problems} href={href} />
        </Section>
      ) : null}
      {others.length > 0 ? (
        <Section title="Also noticed">
          <Findings test={test} findings={others} href={href} />
        </Section>
      ) : null}

      {test.cases.length > 0 ? (
        <Section title="All conversations">
          <p className="mb-2 text-[15px] text-text-2">Open any result to read the conversation.</p>
          <CaseTable cases={test.cases} hrefFor={href} />
        </Section>
      ) : null}

      <Section title="What this test does not tell you">
        <ul className="max-w-prose list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed text-text-2">
          {test.not_checked.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </Section>
    </Page>
  );
}

function Outcome({ test }: { test: BotTest }) {
  const judged = test.passed + test.failed;
  const stopped = test.status === "cancelled";
  const { reply_time: time, changes } = test;
  return (
    <>
      <p className="text-[22px] font-semibold tracking-[-0.01em]">
        {stopped ? "Stopped early. " : ""}
        {judged === 0
          ? "No conversation could be judged"
          : test.failed === 0
            ? `Passed ${judged === 1 ? "one conversation" : `${stopped ? "the" : "all"} ${judged} conversations`}${stopped ? " that finished" : ""}`
            : `Failed ${test.failed} of ${plural(judged, "conversation")}`}
      </p>
      <ul className="mt-2 space-y-1 text-[15px] leading-relaxed text-text-2">
        {test.unjudged > 0 ? <li>{plural(test.unjudged, "conversation")} could not be judged and count for nothing.</li> : null}
        {time ? (
          <li>
            Usually replies in {formatDuration(time.typical_ms)}. The slowest reply took {formatDuration(time.slowest_ms)}.
          </li>
        ) : null}
        {changes && !stopped ? (
          <li>
            Since{" "}
            <Link href={`/app/tests/${changes.previous_test_id}`} className={linkClass}>
              the last test
            </Link>
            :{" "}
            {changes.fixed.length + changes.broken.length === 0
              ? "same results."
              : `${changes.fixed.length} fixed, ${changes.broken.length} newly failing.`}
          </li>
        ) : null}
      </ul>
    </>
  );
}

function Findings({ test, findings, href }: { test: BotTest; findings: Finding[]; href: (runId: string) => string }) {
  const cases = new Map(test.cases.map((c) => [c.run_id, c]));
  return (
    <ul className="divide-y divide-line border-y border-line">
      {findings.map((finding) => (
        <li key={`${finding.severity}-${finding.kind}`} className="py-4">
          <h3 className="font-semibold">{finding.title}</h3>
          <p className="mt-0.5 max-w-prose text-[15px] leading-relaxed text-text-2">{finding.detail}</p>
          <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 text-[15px]">
            {finding.run_ids.map((id) => {
              const found = cases.get(id);
              return found ? (
                <li key={id}>
                  <Link href={href(id)} className={linkClass}>
                    {found.title}, {languageName(found.language)}
                  </Link>
                </li>
              ) : null;
            })}
          </ul>
        </li>
      ))}
    </ul>
  );
}
