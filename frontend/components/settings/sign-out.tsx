"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { failureMessage } from "@/components/ui/interactive";
import { Button, Notice } from "@/components/ui/primitives";
import { api } from "@/lib/api/client";

export function SignOut() {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="space-y-3">
      <Button
        disabled={pending}
        onClick={async () => {
          setPending(true);
          setError(null);
          try {
            await api.logout();
            router.replace("/login?signed_out=1");
            router.refresh();
          } catch (cause) {
            setError(failureMessage(cause, "Signing out failed."));
            setPending(false);
          }
        }}
      >
        {pending ? "Signing out…" : "Sign out"}
      </Button>
      {error ? <Notice tone="bad">{error}</Notice> : null}
    </div>
  );
}
