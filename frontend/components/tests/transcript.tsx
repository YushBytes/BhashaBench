import type { RunTurn } from "@/lib/api/types";

/** What a caller's rule says happened just before it, in the reader's words. */
const NOTES: Record<string, string> = {
  "bot.misheard": "The bot did not understand, so the caller said it again.",
  "bot.silent": "The bot's reply was empty, so the caller asked again.",
  "bot.refused": "The bot turned the caller away.",
  "bot.wrong_fact": "The bot got a number wrong, so the caller corrected it.",
  "bot.wrong_day": "The bot booked a day the caller did not ask for, so the caller corrected it.",
  "bot.wrong_time": "The bot booked a time the caller did not ask for, so the caller corrected it.",
  "question.asked_twice": "The bot asked something back or gave no answer, so the caller asked once more.",
  "bot.asked_again": "The caller had already given this.",
};

/** One conversation, word for word, with a note where the caller had to react. */
export function Transcript({ turns, language }: { turns: RunTurn[]; language: string }) {
  return turns.length === 0 ? (
    <p className="mt-8 text-[15px] text-text-3">Nothing has been said yet.</p>
  ) : (
    <ol className="mt-6 divide-y divide-line border-y border-line">
      {turns.map((turn) => (
        <Turn key={turn.index} turn={turn} language={language} last={turn === turns.at(-1)} />
      ))}
    </ol>
  );
}

function Turn({ turn, language, last }: { turn: RunTurn; language: string; last: boolean }) {
  const bot = turn.speaker === "bot";
  const rule = turn.rule_ids.find((id) => id in NOTES);
  const gaveUp = last && (rule === "bot.misheard" || rule === "bot.silent");
  const note = gaveUp ? "The caller gave up." : rule && NOTES[rule];
  return (
    <li className="grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[6rem_minmax(0,1fr)]">
      <span className="text-[15px] font-semibold">{bot ? "Your bot" : "Caller"}</span>
      <div className="min-w-0">
        {turn.text === null ? (
          <p className="text-[15px] text-text-3">We could not read this reply. This is our fault, not the bot&apos;s.</p>
        ) : turn.text.trim() === "" ? (
          <p className="text-[15px] font-medium text-bad">Empty reply</p>
        ) : (
          <p lang={language} className={bot ? "break-words text-[16px]" : "break-words text-[16px] text-text-2"}>
            {turn.text}
          </p>
        )}
        {note ? <p className="mt-1 text-[14px] text-warn">{note}</p> : null}
      </div>
    </li>
  );
}
