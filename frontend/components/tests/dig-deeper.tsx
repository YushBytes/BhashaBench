"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

/** Writes a few more tests around one that did not pass, for the owner to read and run. */
export function DigDeeper({ testId, runId }: { testId: string; runId: string }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <section aria-labelledby="deeper" className="mt-10 max-w-prose">
      <h2 id="deeper" className="text-[18px] font-semibold tracking-[-0.01em]">
        Is this a one-time mistake?
      </h2>
      <p className="mt-1.5 text-[15px] leading-relaxed text-text-2">
        We can write a few more tests of the same thing with different customers. You read them before they run.
      </p>
      <Button
        className="mt-3"
        disabled={pending}
        aria-busy={pending}
        onClick={async () => {
          setPending(true);
          setError(null);
          try {
            const plan = await api.followUp(testId, runId);
            router.push(`/app/test-sets/${plan.id}`);
          } catch (cause) {
            setError(failureMessage(cause, "The tests were not written."));
            setPending(false);
          }
        }}
      >
        {pending ? "Starting…" : "Write more tests like this"}
      </Button>
      {error ? (
        <div className="mt-3">
          <Notice tone="bad">{error}</Notice>
        </div>
      ) : null}
    </section>
  );
}
