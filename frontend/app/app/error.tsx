"use client";

import { useEffect } from "react";

import { Button, ErrorState } from "@/components/ui/primitives";

/** A page that failed to render. Says so and offers a retry; shows no stand-in data. */
export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <div className="space-y-4">
      <ErrorState
        title="This page did not load"
        detail={`Nothing was changed. Try again.${error.digest ? ` If it keeps failing, quote reference ${error.digest}.` : ""}`}
      />
      <Button onClick={reset}>Try again</Button>
    </div>
  );
}
