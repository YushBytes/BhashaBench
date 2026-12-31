"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Field, Select } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice, type ButtonTone } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import type { CallCondition, StartTestBody } from "@/lib/api/types";
import { CONDITIONS } from "@/lib/bot";

/** Starts a test and opens it. `condition` is for a voice bot: it offers the line to call on. */
export function StartTest({
  botId,
  what,
  label = "Test again",
  tone = "primary",
  disabled = false,
  condition,
}: {
  botId: string;
  what: StartTestBody;
  label?: string;
  tone?: ButtonTone;
  disabled?: boolean;
  condition?: CallCondition;
}) {
  const router = useRouter();
  const [line, setLine] = useState(condition);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-2">
      {line ? (
        <Field id="condition" label="How the call sounds">
          <Select value={line} onChange={(e) => setLine(e.target.value as CallCondition)}>
            {Object.entries(CONDITIONS).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      <Button
        tone={tone}
        disabled={pending || disabled}
        aria-busy={pending}
        className="self-start"
        onClick={async () => {
          setPending(true);
          setError(null);
          try {
            const test = await api.startTest(botId, line ? { ...what, condition: line } : what);
            router.push(`/app/tests/${test.id}`);
          } catch (cause) {
            setError(failureMessage(cause, "The test did not start."));
            setPending(false);
          }
        }}
      >
        {pending ? "Calling your bot…" : label}
      </Button>
      {error ? (
        <div className="max-w-xs">
          <Notice tone="bad">{error}</Notice>
        </div>
      ) : null}
    </div>
  );
}
