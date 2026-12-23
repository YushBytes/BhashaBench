"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApiError } from "@/lib/api/client";
import { Button } from "./primitives";

/** The message an API failure should show, worded by the server when it can be. */
export function failureMessage(cause: unknown, fallback: string): string {
  if (!(cause instanceof ApiError)) return fallback;
  if (cause.kind !== "http") return "We could not reach the server. Check your connection and try again.";
  // The API's messages start in lower case; on screen each is a sentence.
  const text = cause.message.charAt(0).toUpperCase() + cause.message.slice(1);
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

/** Asks once, in the page, before doing something that cannot be undone. */
export function ConfirmAction({
  label,
  confirmLabel,
  consequence,
  onConfirm,
}: {
  label: string;
  confirmLabel: string;
  consequence: string;
  onConfirm: () => Promise<unknown>;
}) {
  const [asking, setAsking] = useState(false);
  const [pending, setPending] = useState(false);
  if (!asking) {
    return (
      <Button tone="danger" onClick={() => setAsking(true)}>
        {label}
      </Button>
    );
  }
  return (
    <div role="group" aria-label={confirmLabel} className="flex flex-wrap items-center gap-2">
      <p className="w-full text-[14px] text-text-2">{consequence}</p>
      <Button
        tone="danger"
        autoFocus
        disabled={pending}
        onClick={async () => {
          setPending(true);
          try {
            await onConfirm();
          } finally {
            setPending(false);
            setAsking(false);
          }
        }}
      >
        {pending ? "Working…" : confirmLabel}
      </Button>
      <Button disabled={pending} onClick={() => setAsking(false)}>
        Keep it
      </Button>
    </div>
  );
}

/** Re-reads the page while something on it is still happening. */
export function RefreshWhile({ active, everyMs = 8000 }: { active: boolean; everyMs?: number }) {
  const router = useRouter();
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      if (!document.hidden) router.refresh();
    }, everyMs);
    return () => clearInterval(timer);
  }, [active, everyMs, router]);
  return null;
}
