"use client";

import { useState } from "react";

import { failureMessage } from "@/components/ui/interactive";
import { Button, ButtonLink, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

/** A button, not an automatic call: mail scanners open links by themselves. */
export function ConfirmEmail() {
  const [state, setState] = useState<"ready" | "pending" | "done">("ready");
  const [error, setError] = useState<string | null>(null);
  if (state === "done") {
    return (
      <div className="space-y-5">
        <Notice tone="ok">Your email address is confirmed.</Notice>
        <ButtonLink tone="primary" href="/app">
          Go to my bots
        </ButtonLink>
      </div>
    );
  }
  return (
    <div className="space-y-5">
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <Button
        tone="primary"
        disabled={state === "pending"}
        onClick={async () => {
          setState("pending");
          setError(null);
          try {
            await api.confirmEmail(window.location.hash.slice(1));
            setState("done");
          } catch (cause) {
            setError(failureMessage(cause, "The address was not confirmed."));
            setState("ready");
          }
        }}
      >
        {state === "pending" ? "Confirming…" : "Confirm my email"}
      </Button>
    </div>
  );
}
