"use client";

import { useState } from "react";

import { PasswordInput } from "@/components/auth/password-input";
import { Field } from "@/components/ui/field";
import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

/** The password is the confirmation: nobody deletes an account by a stray click. */
export function DeleteAccount() {
  const [problem, setProblem] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  return (
    <form
      noValidate
      className="max-w-md space-y-5"
      onSubmit={async (event) => {
        event.preventDefault();
        const password = String(new FormData(event.currentTarget).get("password") ?? "");
        setProblem(password ? undefined : "Enter your password.");
        if (!password) return;
        setPending(true);
        setError(null);
        try {
          await api.deleteAccount(password);
          window.location.replace("/login?deleted=1"); // a full load, so no page keeps old data
        } catch (cause) {
          setError(failureMessage(cause, "The account was not deleted."));
          setPending(false);
        }
      }}
    >
      <p className="text-[15px] leading-relaxed text-text-2">
        This deletes your account, your bots and every test and conversation. It cannot be undone.
      </p>
      <Field id="delete-password" label="Your password" error={problem}>
        <PasswordInput name="password" autoComplete="current-password" />
      </Field>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <Button type="submit" tone="danger" disabled={pending}>
        {pending ? "Deleting…" : "Delete my account"}
      </Button>
    </form>
  );
}
