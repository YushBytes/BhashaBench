import Link from "next/link";
import { Suspense } from "react";

import { AuthShell } from "@/components/auth/auth-shell";
import { ForgotForm } from "@/components/auth/forgot-form";
import { ErrorState, Notice, Skeleton, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";

export const metadata = { title: "Forgot your password" };

export default function ForgotPasswordPage() {
  return (
    <AuthShell title="Forgot your password?" lead="We email you a link to choose a new one.">
      <Suspense fallback={<Skeleton className="h-40 w-full" />}>
        <Gate />
      </Suspense>
      <p className="mt-6 text-[15px]">
        <Link href="/login" className={linkClass}>
          Back to sign in
        </Link>
      </p>
    </AuthShell>
  );
}

async function Gate() {
  let enabled: boolean;
  try {
    enabled = (await api.authOptions({ cache: "no-store" })).email_enabled;
  } catch (error) {
    return (
      <ErrorState
        title="This is not available right now"
        detail={error instanceof ApiError ? error.message : "The server did not answer."}
      />
    );
  }
  return enabled ? (
    <ForgotForm />
  ) : (
    <Notice tone="warn">This site cannot send email. Ask the person who runs it for a reset link.</Notice>
  );
}
