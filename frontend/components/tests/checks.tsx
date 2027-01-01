import { cx } from "@/components/ui/primitives";
import type { CaseCheck, TestCase } from "@/lib/api/types";

const ANSWER = {
  pass: ["Passed", "text-ok"],
  fail: ["Failed", "text-bad"],
  unclear: ["Not clear", "text-text-3"],
  look: ["Look at this yourself", "text-text"],
} satisfies Record<CaseCheck["status"], [string, string]>;

/** What the owner asked for beside what the bot did. */
export function Evidence({ check }: { check: CaseCheck }) {
  return (
    <dl className="mt-1.5 max-w-prose space-y-1 border-l-2 border-line pl-3 text-[15px] leading-relaxed text-text-2">
      <div className="break-words">
        <dt className="inline font-semibold text-text">Expected: </dt>
        <dd className="inline">{check.says}</dd>
      </div>
      <div className="break-words">
        <dt className="inline font-semibold text-text">What happened: </dt>
        <dd className="inline">
          {check.quote ? <q>{check.quote}</q> : check.reason}
        </dd>
      </div>
    </dl>
  );
}

/** What a test written for the bot judged it on, with the words that prove it. */
export function Checks({ found }: { found: TestCase }) {
  if (found.checks.length === 0 && !found.situation) return null;
  return (
    <section aria-labelledby="checks" className="mt-8">
      {found.situation ? (
        <p className="max-w-prose text-[15px] leading-relaxed text-text-2">
          <strong className="font-semibold text-text">What the customer was told: </strong>
          {found.situation}
        </p>
      ) : null}
      {found.checks.length > 0 ? (
        <>
          <h2 id="checks" className="mt-6 text-[18px] font-semibold tracking-[-0.01em]">
            What we checked
          </h2>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {found.checks.map((check) => {
              const [word, tone] = ANSWER[check.status];
              return (
                <li key={check.says} className="space-y-1.5 py-4 text-[15px] leading-relaxed">
                  <p className="break-words text-[16px]">
                    <strong className={cx("font-semibold", tone)}>{word}</strong>
                    {check.status === "fail" || check.status === "look" ? null : `. ${check.says}`}
                  </p>
                  {check.status === "fail" || check.status === "look" ? <Evidence check={check} /> : null}
                  <p className="max-w-prose break-words text-text-2">
                    {check.reason} <span className="text-text-3">({check.decided_by === "rule" ? "Decided by a fixed rule" : "Read by an AI, which can be wrong"})</span>
                  </p>
                  {check.quote && check.status !== "fail" && check.status !== "look" ? (
                    <p className="max-w-prose break-words text-text-2">
                      Your bot said: <q>{check.quote}</q>
                    </p>
                  ) : null}
                  {check.possible_cause ? (
                    <p className="max-w-prose text-text-2">
                      <strong className="font-semibold text-text">Possible cause, a guess: </strong>
                      {check.possible_cause}
                    </p>
                  ) : null}
                  {check.suggestion ? (
                    <p className="max-w-prose text-text-2">
                      <strong className="font-semibold text-text">What to try: </strong>
                      {check.suggestion}
                    </p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      ) : null}
    </section>
  );
}
