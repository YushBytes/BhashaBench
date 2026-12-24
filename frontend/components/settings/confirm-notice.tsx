"use client";

import { useState } from "react";

import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

/** Shown until the address is confirmed. */
export function ConfirmNotice({ email }: { email: string }) {
  const [state, setState] = useState<"ready" | "pending" | "sent">("ready");
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="mb-8 space-y-3">
      <Notice tone={error ? "bad" : "warn"}>
        {error ??
          (state === "sent"
            ? `We sent a new link to ${email}.`
            : `Confirm your email to test a bot. We sent a link to ${email}.`)}
      </Notice>
      <Button
        disabled={state !== "ready"}
        onClick={async () => {
          setState("pending");
          setError(null);
          try {
            await api.sendConfirmation();
            setState("sent");
          } catch (cause) {
            setError(failureMessage(cause, "The email was not sent."));
            setState("ready");
          }
        }}
      >
        {state === "pending" ? "Sending…" : "Send it again"}
      </Button>
    </div>
  );
}
