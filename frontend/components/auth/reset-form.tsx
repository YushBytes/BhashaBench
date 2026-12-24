"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { PasswordInput } from "@/components/auth/password-input";
import { Field } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";
import { passwordProblem } from "@/lib/password";

/** The link's token sits after the `#`, which a browser never sends anywhere. */
export function ResetForm() {
  const router = useRouter();
  const [problem, setProblem] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  return (
    <form
      noValidate
      className="space-y-5"
      onSubmit={async (event) => {
        event.preventDefault();
        const password = String(new FormData(event.currentTarget).get("password") ?? "");
        const wrong = passwordProblem(password) ?? undefined;
        setProblem(wrong);
        if (wrong) return;
        const token = window.location.hash.slice(1);
        if (!token) {
          setError("This link is incomplete. Copy the whole link from the email.");
          return;
        }
        setPending(true);
        setError(null);
        try {
          await api.resetPassword(token, password);
          router.replace("/login?password_changed=1");
        } catch (cause) {
          setError(failureMessage(cause, "The password was not changed."));
          setPending(false);
        }
      }}
    >
      <Field id="password" label="New password" error={problem} hint="At least 12 characters. This signs you out everywhere.">
        <PasswordInput name="password" autoComplete="new-password" />
      </Field>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <Button type="submit" tone="primary" className="w-full" disabled={pending}>
        {pending ? "Saving…" : "Save new password"}
      </Button>
    </form>
  );
}
