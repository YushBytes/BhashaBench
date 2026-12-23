"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { RefreshWhile, failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { Opinion as OpinionData } from "@/lib/api/types";

const ANSWER = { pass: "Yes", fail: "No", uncertain: "Not sure" };

/**
 * What a free AI model on this computer thinks of the conversation. Kept
 * apart from the result in place, colour and words: it is an opinion.
 */
export function Opinion({ runId, opinion, mayAsk }: { runId: string; opinion: OpinionData; mayAsk: boolean }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { status } = opinion;
  if (status === "off" || (status === "none" && !mayAsk)) return null;

  async function ask() {
    setPending(true);
    setError(null);
    try {
      await api.askOpinion(runId);
      router.refresh();
    } catch (cause) {
      setError(failureMessage(cause, "The AI could not be asked."));
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="opinion" className="mt-12">
      <h2 id="opinion" className="text-[19px] font-semibold tracking-[-0.01em]">
        What an AI thinks
      </h2>
      <p className="mt-1.5 max-w-prose text-[15px] leading-relaxed text-text-2">
        A free AI model on this computer can read this conversation and look for things our fixed rules miss. It can be wrong, and it
        never changes the result above.
      </p>
      <RefreshWhile active={status === "reading"} everyMs={4000} />
      <div className="mt-4 space-y-4">
        {status === "done" ? (
          <dl className="divide-y divide-line border-y border-line">
            {opinion.judgements.map((j) => (
              <div key={j.question} className="py-4">
                <dt className="text-[15px] text-text-2">{j.question}</dt>
                <dd className="mt-1 break-words text-[16px]">
                  <strong className="font-semibold">{ANSWER[j.answer]}.</strong> {j.reason}
                </dd>
              </div>
            ))}
          </dl>
        ) : null}
        {status === "reading" ? <p role="status">Reading the conversation. This can take a few minutes; you can leave this page.</p> : null}
        {status === "failed" ? <Notice tone="warn">{opinion.problem}</Notice> : null}
        {error ? <Notice tone="bad">{error}</Notice> : null}
        {mayAsk && status !== "reading" ? (
          <Button disabled={pending} onClick={ask}>
            {pending ? "Asking…" : status === "none" ? "Ask the AI" : "Ask again"}
          </Button>
        ) : null}
        {opinion.model ? <p className="text-[14px] text-text-3">Model: {opinion.model}. Nobody has measured yet how often it is right.</p> : null}
      </div>
    </section>
  );
}
