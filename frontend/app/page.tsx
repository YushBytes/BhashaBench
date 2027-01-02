import Link from "next/link";

import { Logo } from "@/components/brand/logo";
import { CaseTable } from "@/components/tests/case-table";
import { ButtonLink, linkClass } from "@/components/ui/primitives";
import type { CaseStatus } from "@/lib/api/types";

/**
 * A real result, copied from a test of `backend/reference_bot` answering from
 * `practice.json`; `backend/tests/test_bot_tests.py` asserts the same ten
 * outcomes. Labelled as our practice bot wherever it is shown.
 */
const SITUATIONS: [key: string, title: string, question: string, status: CaseStatus][] = [
  ["simple", "Simple booking", "Can it do the basic job?", "passed"],
  ["all_at_once", "Everything in one sentence", "Does it use what the caller already said?", "passed"],
  ["mixed_language", "Hindi and English mixed", "Does it follow everyday mixed speech?", "passed"],
  ["vague", "Unclear request", "Does it work out what the caller needs?", "failed"],
  ["missing_detail", "Caller has no phone number", "Can it carry on when a detail is missing?", "passed"],
];
const PRACTICE_RESULT = SITUATIONS.flatMap(([key, title, question, status]) =>
  ["en-IN", "hi-IN"].map((language) => ({
    run_id: `${key}-${language}`,
    case: key,
    title,
    question,
    language,
    status,
    category: null,
  })),
);

const STEPS = [
  ["Connect your bot", "Paste its link, its API key and one example message. Your bot stays as it is."],
  ["Say what it does", "Describe it in your own words. We turn that into a list of tasks, facts and rules, and you correct it."],
  ["Get tests made for it", "10, 25 or 50 conversations, each about something on your list. Change or remove any of them."],
  ["Read what went wrong", "An AI customer talks to your bot. Every failure shows your bot's own words and what to try."],
  ["Fix it and test again", "The same conversations run again, so you see what got fixed and what broke."],
];

export default function HomePage() {
  return (
    <>
      <header className="mx-auto flex h-16 w-full max-w-5xl items-center justify-between gap-4 px-5">
        <Logo />
        <nav aria-label="Main">
          <ButtonLink href="/login">Sign in</ButtonLink>
        </nav>
      </header>

      <main id="main" className="mx-auto w-full max-w-5xl px-5 pb-24">
        <div className="max-w-2xl pb-14 pt-16 sm:pt-24">
          <h1 className="text-balance text-[36px] font-semibold leading-[1.1] tracking-[-0.03em] sm:text-[52px]">
            Find out where your chatbot fails
          </h1>
          <p className="mt-5 max-w-xl text-pretty text-[18px] leading-relaxed text-text-2">
            Tell BhashaBench what your bot is for. It writes tests for exactly that, talks to your bot in Hindi and English, and
            shows you every conversation that went wrong.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <ButtonLink tone="primary" href="/signup" className="h-12 px-6 text-[16px]">
              Test your bot
            </ButtonLink>
            <ButtonLink href="/demo" className="h-12 px-6 text-[16px]">
              See an example result
            </ButtonLink>
          </div>
        </div>

        <section aria-labelledby="example" className="rounded-xl border border-line px-5 py-6 sm:px-8 sm:py-8">
          <h2 id="example" className="text-[22px] font-semibold tracking-[-0.01em]">
            Failed 2 of 10 conversations
          </h2>
          <p className="mt-1.5 max-w-prose text-[15px] leading-relaxed text-text-2">
            A real result from our own practice bot. When a caller described a fever but never said the word appointment, the bot did
            not understand, in either language.
          </p>
          <div className="mt-5">
            <CaseTable cases={PRACTICE_RESULT} />
          </div>
        </section>

        <section aria-labelledby="how" className="mt-20">
          <h2 id="how" className="text-[26px] font-semibold tracking-[-0.02em]">
            How it works
          </h2>
          <ol className="mt-6 grid gap-x-10 gap-y-7 sm:grid-cols-2">
            {STEPS.map(([title, text], index) => (
              <li key={title}>
                <h3 className="font-semibold">
                  {index + 1}. {title}
                </h3>
                <p className="mt-1 max-w-sm text-[15px] leading-relaxed text-text-2">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="limits" className="mt-20 max-w-2xl">
          <h2 id="limits" className="text-[26px] font-semibold tracking-[-0.02em]">
            What you can test today
          </h2>
          <p className="mt-4 text-[16px] leading-relaxed text-text-2">
            Any chatbot that answers over the web with JSON, whatever its job. Your bot does not have to change: paste one message
            it accepts and one reply it sends, and we work out the rest. Whoever built it can check{" "}
            <a
              href="https://github.com/YushBytes/BhashaBench/blob/main/docs/guides/CONNECT_YOUR_BOT.md"
              target="_blank"
              rel="noreferrer"
              className={linkClass}
            >
              the connection guide
            </a>
            . Voice bots can be tested if they use our voice format. We cannot test phone calls yet.
          </p>
        </section>
      </main>

      <footer className="border-t border-line">
        <p className="mx-auto w-full max-w-5xl px-5 py-6 text-[14px] text-text-3">
          BhashaBench, all rights reserved.{" "}
          <a href="https://github.com/YushBytes/BhashaBench" target="_blank" rel="noreferrer" className={linkClass}>
            See the code
          </a>{" "}
          or read{" "}
          <Link href="/privacy" className={linkClass}>
            what we store
          </Link>
          .
        </p>
      </footer>
    </>
  );
}
