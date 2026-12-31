import { cx } from "@/components/ui/primitives";
import type { CaseCheck, TestCase } from "@/lib/api/types";

const ANSWER = {
  pass: ["Passed", "text-ok"],
  fail: ["Failed", "text-bad"],
  unclear: ["Not clear", "text-text-3"],
  look: ["Look at this yourself", "text-text"],
} satisfies Record<CaseCheck["status"], [string, string]>;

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
                    <strong className={cx("font-semibold", tone)}>{word}.</strong> {check.says}
                  </p>
                  <p className="max-w-prose break-words text-text-2">
                    {check.reason} <span className="text-text-3">({check.decided_by === "rule" ? "Decided by a fixed rule" : "Read by an AI, which can be wrong"})</span>
                  </p>
                  {check.quote ? (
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
