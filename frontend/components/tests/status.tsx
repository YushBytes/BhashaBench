import { Check, CircleDashed, CircleHelp, LoaderCircle, Minus, X } from "lucide-react";

import { cx } from "@/components/ui/primitives";
import type { CaseStatus } from "@/lib/api/types";

const STATUS = {
  passed: { label: "Passed", icon: Check, tone: "text-ok" },
  failed: { label: "Failed", icon: X, tone: "text-bad" },
  unjudged: { label: "Not judged", icon: Minus, tone: "text-text-3" },
  inconclusive: { label: "Not clear", icon: CircleHelp, tone: "text-text-3" },
  running: { label: "Talking now", icon: LoaderCircle, tone: "text-text-2" },
  waiting: { label: "Waiting", icon: CircleDashed, tone: "text-text-3" },
} satisfies Record<CaseStatus, unknown>;

/** A result, always as a word: colour and icon only repeat it. */
export function CaseBadge({ status, linked = false }: { status: CaseStatus; linked?: boolean }) {
  const { label, icon: Icon, tone } = STATUS[status];
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap font-medium", tone)}>
      <Icon aria-hidden="true" strokeWidth={2.5} className={cx("size-4 shrink-0", status === "running" && "animate-spin")} />
      <span className={linked ? "underline decoration-line-strong underline-offset-4 hover:decoration-current" : undefined}>{label}</span>
    </span>
  );
}
