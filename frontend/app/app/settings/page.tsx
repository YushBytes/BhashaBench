import { Suspense } from "react";

import { PasswordForm } from "@/components/settings/password-form";
import { SignOut } from "@/components/settings/sign-out";
import { ErrorState, Page, PageSkeleton, Section } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api/client";
import { loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";

export const metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Settings />
    </Suspense>
  );
}

async function Settings() {
  let user;
  try {
    user = (await loadContext()).me.user;
  } catch (error) {
    signInAgainIfExpired(error);
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="Your settings could not be loaded" detail={error.message} />;
  }
  return (
    <Page title="Settings" lead={`Signed in as ${user.display_name}, ${user.email}`}>
      <SignOut />
      <Section title="Change password">
        <PasswordForm email={user.email} />
      </Section>
    </Page>
  );
}
