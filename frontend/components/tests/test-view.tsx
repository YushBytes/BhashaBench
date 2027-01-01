"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { CaseTable } from "./case-table";
import { Evidence } from "./checks";
import { StartTest } from "./start-test";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice, Page, Section, cx, linkClass } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { BotTest, Finding, TestCase } from "@/lib/api/types";
import { CONDITIONS, again } from "@/lib/bot";
import { formatDate, formatDuration, languageName, plural } from "@/lib/format";

const POLL_MS = 2000;
/** Something noticed in more conversations than this is a habit: naming each one adds nothing. */
const MANY = 4;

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

  const done = test.passed + test.failed + test.unjudged + test.inconclusive;
  const written = test.cases.some((c) => c.category !== null);
  const href = (runId: string) => (demo ? `/demo/${runId}` : `/app/tests/${test.id}/${runId}`);
  const problems = test.findings.filter((f) => f.severity === "problem");
  const others = test.findings.filter((f) => f.severity !== "problem");

  return (
    <Page
      back={demo ? { href: "/", label: "Home" } : test.integration_id ? { href: `/app/bots/${test.integration_id}`, label: test.bot_name } : { href: "/app", label: "My bots" }}
      title={test.bot_name}
      lead={`${written ? "Tests written for this bot" : `${test.pack_name} test`} in ${test.languages.map(languageName).join(" and ")}, ${test.condition === "clean" ? "" : `${CONDITIONS[test.condition].toLowerCase()}, `}${formatDate(test.created_at)}`}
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
          <>
            {test.passed < test.total ? (
              <StartTest
                botId={test.integration_id}
                what={{ retest_of: test.id, only_not_passed: true }}
                label="Test only what did not pass"
                tone="secondary"
              />
            ) : null}
            <StartTest botId={test.integration_id} what={again(test)} condition={test.voice ? test.condition : undefined} />
          </>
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

      {!running && test.changes ? <Changed test={test} href={href} /> : null}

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

      {!running && written ? <Areas cases={test.cases} /> : null}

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
        {test.unjudged > 0 ? <li>{plural(test.unjudged, "conversation")} could not be judged. Not counted.</li> : null}
        {test.inconclusive > 0 ? (
          <li>{plural(test.inconclusive, "conversation")} ended without a clear yes or no. Not counted, so read {test.inconclusive === 1 ? "it" : "them"} yourself.</li>
        ) : null}
        {time ? (
          <li>
            Usually replies in {formatDuration(time.typical_ms)}
            {changes?.typical_ms_before ? `, before in ${formatDuration(changes.typical_ms_before)}` : ""}. The slowest reply took {formatDuration(time.slowest_ms)}.
          </li>
        ) : null}
        {changes && !stopped ? (
          <li>
            Since{" "}
            <Link href={`/app/tests/${changes.previous_test_id}`} className={linkClass}>
              the last test
            </Link>
            {changes.previous_condition === test.condition ? "" : ` (${CONDITIONS[changes.previous_condition].toLowerCase()})`}:{" "}
            {changes.fixed.length + changes.broken.length === 0
              ? "same results."
              : `${changes.fixed.length} fixed, ${changes.broken.length} newly failing.`}
            {changes.same > 0
              ? ` Of the ${plural(changes.same, "conversation")} in both, ${changes.passed_before} passed then and ${changes.passed_now} now.`
              : ""}
          </li>
        ) : null}
      </ul>
    </>
  );
}

/** Which conversations came out differently from the last time. */
function Changed({ test, href }: { test: BotTest; href: (runId: string) => string }) {
  const { fixed = [], broken = [] } = test.changes ?? {};
  if (fixed.length + broken.length === 0) return null;
  const named = (ids: string[], word: string, tone: string) =>
    test.cases
      .filter((c) => ids.includes(c.run_id))
      .map((c) => (
        <li key={c.run_id} className="flex justify-between gap-6 py-2.5">
          <Link href={href(c.run_id)} className={linkClass}>
            {c.title}, {languageName(c.language)}
          </Link>
          <span className={cx("shrink-0 font-medium", tone)}>{word}</span>
        </li>
      ));
  return (
    <Section title="What changed since the last test">
      <ul className="divide-y divide-line border-y border-line text-[15px]">
        {named(broken, "Newly failing", "text-bad")}
        {named(fixed, "Fixed", "text-ok")}
      </ul>
    </Section>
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
          {finding.severity !== "problem" && finding.run_ids.length > MANY ? (
            <p className="mt-1 text-[15px] text-text-3">In {finding.run_ids.length} conversations.</p>
          ) : (
          <ul className={cx("mt-2 text-[15px]", finding.severity === "problem" ? "space-y-4" : "flex flex-wrap gap-x-5 gap-y-1.5")}>
            {finding.run_ids.map((id) => {
              const found = cases.get(id);
              const failed = finding.severity === "problem" ? found?.checks.find((c) => c.status === "fail") : undefined;
              return found ? (
                <li key={id}>
                  <Link href={href(id)} className={linkClass}>
                    {found.title}, {languageName(found.language)}
                  </Link>
                  {failed ? <Evidence check={failed} /> : null}
                </li>
              ) : null;
            })}
          </ul>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Which parts of the bot, and which languages, do worst. */
function Areas({ cases }: { cases: TestCase[] }) {
  const judged = cases.filter((c) => c.status === "passed" || c.status === "failed");
  const count = (name: (c: TestCase) => string) => {
    const rows = new Map<string, { passed: number; of: number }>();
    for (const found of judged) {
      const row = rows.get(name(found)) ?? { passed: 0, of: 0 };
      rows.set(name(found), { passed: row.passed + (found.status === "passed" ? 1 : 0), of: row.of + 1 });
    }
    return [...rows.entries()].sort(([, a], [, b]) => a.passed / a.of - b.passed / b.of);
  };
  const languages = count((c) => languageName(c.language));
  const rows = [...count((c) => c.category_name ?? "Other"), ...(languages.length > 1 ? languages : [])];
  if (rows.length === 0) return null;
  return (
    <Section title="How each part did">
      <dl className="max-w-md divide-y divide-line border-y border-line text-[15px]">
        {rows.map(([name, { passed, of }]) => (
          <div key={name} className="flex justify-between gap-6 py-2.5">
            <dt>{name}</dt>
            <dd className={passed < of ? "font-medium text-bad" : "font-medium text-ok"}>
              {passed} of {of} passed
            </dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}
