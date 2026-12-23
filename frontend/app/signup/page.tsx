import { Suspense } from "react";

import { AuthShell } from "@/components/auth/auth-shell";
import { SignupForm } from "@/components/auth/signup-form";
import { ButtonLink, ErrorState, Notice, Skeleton } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";

export const metadata = { title: "Create an account" };

export default function SignupPage() {
  return (
    <AuthShell title="Create an account" lead="Then connect your bot and test it.">
      <Suspense fallback={<Skeleton className="h-80 w-full" />}>
        <SignupGate />
      </Suspense>
    </AuthShell>
  );
}

/** The form only where this deployment allows sign-up (`AUTH_ALLOW_SIGNUP`). */
async function SignupGate() {
  let enabled: boolean;
  try {
    enabled = (await api.authOptions({ cache: "no-store" })).signup_enabled;
  } catch (error) {
    return (
      <ErrorState title="Sign-up is not available right now" detail={error instanceof ApiError ? error.message : "The server did not answer."} />
    );
  }
  if (!enabled) {
    return (
      <div className="space-y-4">
        <Notice tone="warn">New accounts are closed on this site. Ask the person who runs it to make one for you.</Notice>
        <ButtonLink href="/login">Back to sign in</ButtonLink>
      </div>
    );
  }
  return <SignupForm />;
}
