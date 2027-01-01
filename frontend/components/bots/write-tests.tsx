"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Choice, Field, Input } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import { languageName } from "@/lib/format";

/** `SIZES` and `MAX_TESTS` in backend/app/generation/planner.py. */
const SIZES = [
  ["quick", "Quick, about 10 tests"],
  ["standard", "Standard, about 25 tests"],
  ["deep", "Deep, about 50 tests"],
  ["custom", "Another number"],
] as const;
const MAX_TESTS = 50;

/** Asks for tests written from the bot's profile, then opens them. */
export function WriteTests({ botId, languages }: { botId: string; languages: string[] }) {
  const router = useRouter();
  const [size, setSize] = useState<(typeof SIZES)[number][0]>("quick");
  const [count, setCount] = useState("15");
  const [chosen, setChosen] = useState(languages);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function write() {
    const number = Number(count);
    if (size === "custom" && !(Number.isInteger(number) && number >= 1 && number <= MAX_TESTS)) {
      setError(`Enter a number from 1 to ${MAX_TESTS}.`);
      return;
    }
    if (chosen.length === 0) {
      setError("Choose at least one language.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const plan = await api.createPlan(botId, {
        ...(size === "custom" ? { size: null, count: number } : { size }),
        languages: chosen,
      });
      router.push(`/app/test-sets/${plan.id}`);
    } catch (cause) {
      setError(failureMessage(cause, "The tests were not written."));
      setPending(false);
    }
  }

  return (
    <form
      noValidate
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void write();
      }}
    >
      <fieldset>
        <legend className="text-[15px] font-medium">How many tests?</legend>
        <div className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {SIZES.map(([key, label]) => (
            <Choice key={key} type="radio" name="size" checked={size === key} onChange={() => setSize(key)} label={label} />
          ))}
        </div>
      </fieldset>
      {size === "custom" ? (
        <div className="max-w-40">
          <Field id="count" label={`Tests, 1 to ${MAX_TESTS}`}>
            <Input type="number" min={1} max={MAX_TESTS} value={count} onChange={(e) => setCount(e.target.value)} />
          </Field>
        </div>
      ) : null}
      {languages.length > 1 ? (
        <fieldset>
          <legend className="text-[15px] font-medium">Languages</legend>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
            {languages.map((tag) => (
              <Choice
                key={tag}
                type="checkbox"
                checked={chosen.includes(tag)}
                onChange={(e) => setChosen(languages.filter((l) => (l === tag ? e.target.checked : chosen.includes(l))))}
                label={languageName(tag)}
              />
            ))}
          </div>
        </fieldset>
      ) : null}
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <Button type="submit" tone="primary" disabled={pending} aria-busy={pending}>
        {pending ? "Starting…" : "Write the tests"}
      </Button>
    </form>
  );
}
