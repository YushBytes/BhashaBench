import Link from "next/link";

import { CaseBadge } from "./status";
import type { TestCase } from "@/lib/api/types";
import { languageName } from "@/lib/format";

/** One row per situation, one column per language. Tests written for one bot
 *  differ in each language, so there each is a row that names its language. */
export function CaseTable({
  cases,
  hrefFor,
}: {
  cases: Pick<TestCase, "run_id" | "case" | "title" | "question" | "language" | "status" | "category">[];
  /** Omitted where the conversations cannot be opened (the public page). */
  hrefFor?: (runId: string) => string;
}) {
  const written = cases.some((c) => c.category !== null);
  const languages = written ? [""] : [...new Set(cases.map((c) => c.language))];
  const rows = [...new Map(cases.map((c) => [c.case, c])).values()];
  return (
    <table className="w-full border-collapse text-left text-[15px]">
      <thead>
        <tr className="border-b border-line text-[14px] text-text-3">
          <th scope="col" className="py-2.5 pr-4 font-normal">
            Situation
          </th>
          {languages.map((language) => (
            <th key={language} scope="col" className="w-28 py-2.5 pr-2 font-normal sm:w-36">
              {language ? languageName(language) : "Result"}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.case} className="border-line align-top not-last:border-b">
            <th scope="row" className="py-3.5 pr-4 font-normal">
              <span className="block font-medium">{row.title}</span>
              <span className="mt-0.5 block break-words text-[14px] leading-snug text-text-3">
                {row.question}
                {written ? ` In ${languageName(row.language)}.` : null}
              </span>
            </th>
            {languages.map((language) => {
              const cell = cases.find((c) => c.case === row.case && (written || c.language === language));
              if (!cell) return <td key={language} />;
              const open = hrefFor && cell.status !== "waiting";
              return (
                <td key={language} className="py-3.5 pr-2">
                  {open ? (
                    <Link
                      href={hrefFor(cell.run_id)}
                      aria-label={`${row.title}, ${languageName(cell.language)}: read the conversation`}
                      className="rounded"
                    >
                      <CaseBadge status={cell.status} linked />
                    </Link>
                  ) : (
                    <CaseBadge status={cell.status} />
                  )}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
