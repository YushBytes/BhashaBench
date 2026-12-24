"use client";

import { Field, Input } from "@/components/ui/field";
import { Button } from "@/components/ui/primitives";
import type { BotFact } from "@/lib/api/types";

/** The server's limit: `Facts` in backend/app/schemas/integration.py. */
const MAX_FACTS = 5;

export function factProblem(facts: BotFact[], index: number): string | null {
  const question = facts[index].question.trim();
  const answer = facts[index].answer.trim();
  if (!question || !answer) return "Enter both the question and its right answer.";
  if (question.length < 3) return "Write the whole question.";
  if (!/[\p{L}\p{N}]/u.test(answer)) return "The answer needs a word or a number.";
  const same = facts.findIndex((f) => f.question.trim().toLowerCase() === question.toLowerCase());
  return same < index ? "This question is already in the list." : null;
}

/** Optional questions the bot must get right, each asked in every test. */
export function FactFields({
  facts,
  showProblems,
  onChange,
}: {
  facts: BotFact[];
  showProblems: boolean;
  onChange: (facts: BotFact[]) => void;
}) {
  const change = (index: number, part: Partial<BotFact>) =>
    onChange(facts.map((fact, i) => (i === index ? { ...fact, ...part } : fact)));
  return (
    <fieldset aria-describedby="facts-hint">
      <legend className="text-[15px] font-medium">What must your bot get right? (optional)</legend>
      <p id="facts-hint" className="mt-1.5 text-[14px] leading-relaxed text-text-3">
        Add questions your customers ask, such as prices or opening hours. We ask each one and look for your answer in the reply.
        Put commas between parts: 9 AM, 6 PM.
      </p>
      {facts.map((fact, index) => {
        const problem = showProblems ? factProblem(facts, index) : null;
        return (
          <div key={index} role="group" aria-label={`Question ${index + 1}`} className="mt-4 space-y-3 border-t border-line pt-4">
            <Field id={`fact-question-${index}`} label="Question" error={problem}>
              <Input
                maxLength={200}
                autoComplete="off"
                value={fact.question}
                onChange={(e) => change(index, { question: e.target.value })}
                placeholder="What does a visit cost?"
              />
            </Field>
            <Field id={`fact-answer-${index}`} label="Right answer">
              <Input
                maxLength={100}
                autoComplete="off"
                value={fact.answer}
                onChange={(e) => change(index, { answer: e.target.value })}
                placeholder="500"
              />
            </Field>
            <Button
              aria-label={`Remove question ${index + 1}`}
              onClick={() => onChange(facts.filter((_, i) => i !== index))}
            >
              Remove
            </Button>
          </div>
        );
      })}
      {facts.length < MAX_FACTS ? (
        <div className="mt-4">
          <Button onClick={() => onChange([...facts, { question: "", answer: "" }])}>Add a question</Button>
        </div>
      ) : null}
    </fieldset>
  );
}
