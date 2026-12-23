"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice, type ButtonTone } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

/** Runs the same test on the same bot, then opens it. */
export function TestAgain({
  botId,
  pack,
  languages,
  tone = "primary",
}: {
  botId: string;
  pack: string;
  languages: string[];
  tone?: ButtonTone;
}) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-2">
      <Button
        tone={tone}
        disabled={pending}
        className="self-start"
        onClick={async () => {
          setPending(true);
          setError(null);
          try {
            const test = await api.startTest(botId, { pack, languages });
            router.push(`/app/tests/${test.id}`);
          } catch (cause) {
            setError(failureMessage(cause, "The test did not start."));
            setPending(false);
          }
        }}
      >
        {pending ? "Calling your bot…" : "Test again"}
      </Button>
      {error ? (
        <div className="max-w-xs">
          <Notice tone="bad">{error}</Notice>
        </div>
      ) : null}
    </div>
  );
}
