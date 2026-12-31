"use client";

import { useState } from "react";

import { StartTest } from "@/components/tests/start-test";
import { Choice, Field, Select } from "@/components/ui/field";
import type { TestPack } from "@/lib/api/types";
import { VOICE_LANGUAGE } from "@/lib/bot";
import { languageName } from "@/lib/format";

/** The ready-made packs: the same conversations for every bot, so results can
 *  be compared between bots and over time. */
export function StandardTest({ botId, packs, voice }: { botId: string; packs: TestPack[]; voice: boolean }) {
  const [key, setKey] = useState(packs[0].key);
  const pack = packs.find((p) => p.key === key) ?? packs[0];
  const [languages, setLanguages] = useState(voice ? [VOICE_LANGUAGE] : pack.languages);
  return (
    <div className="space-y-4">
      <div className="max-w-xs">
        <Field id="pack" label="What does your bot do?">
          <Select value={key} onChange={(e) => setKey(e.target.value)}>
            {packs.map((p) => (
              <option key={p.key} value={p.key}>
                {p.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <fieldset>
        <legend className="text-[15px] font-medium">Languages</legend>
        <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
          {pack.languages.map((tag) => (
            <Choice
              key={tag}
              type="checkbox"
              checked={languages.includes(tag)}
              onChange={(e) => setLanguages(pack.languages.filter((l) => (l === tag ? e.target.checked : languages.includes(l))))}
              label={languageName(tag)}
            />
          ))}
        </div>
      </fieldset>
      <StartTest
        botId={botId}
        what={{ pack: pack.key, languages }}
        tone="secondary"
        condition={voice ? "clean" : undefined}
        disabled={languages.length === 0}
        label={`Run ${pack.cases.length} standard conversations${languages.length > 1 ? " in each language" : ""}`}
      />
    </div>
  );
}
