"use client";

import { useState } from "react";

import { Field, Input } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

/** Never says whether the address has an account, because the API does not. */
export function ForgotForm() {
  const [error, setError] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | undefined>();
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  if (sentTo) {
    return (
      <Notice tone="ok">
        If {sentTo} has an account, a link is on its way. It works for one hour. Check your spam folder too.
      </Notice>
    );
  }
  return (
    <form
      noValidate
      className="space-y-5"
      onSubmit={async (event) => {
        event.preventDefault();
        const email = String(new FormData(event.currentTarget).get("email") ?? "").trim();
        const wrong = email.includes("@") ? undefined : "Enter your email address.";
        setProblem(wrong);
        if (wrong) return;
        setPending(true);
        setError(null);
        try {
          await api.forgotPassword(email);
          setSentTo(email);
        } catch (cause) {
          setError(failureMessage(cause, "The email was not sent."));
          setPending(false);
        }
      }}
    >
      <Field id="email" label="Email" error={problem}>
        <Input name="email" type="email" autoComplete="email" inputMode="email" maxLength={320} />
      </Field>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <Button type="submit" tone="primary" className="w-full" disabled={pending}>
        {pending ? "Sending…" : "Send me a link"}
      </Button>
    </form>
  );
}
