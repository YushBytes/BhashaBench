import { Suspense } from "react";

import { ConfirmNotice } from "@/components/settings/confirm-notice";
import { DeleteAccount } from "@/components/settings/delete-account";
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
  let me;
  try {
    me = (await loadContext()).me;
  } catch (error) {
    signInAgainIfExpired(error);
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="Your settings could not be loaded" detail={error.message} />;
  }
  const { user } = me;
  return (
    <Page title="Settings" lead={`Signed in as ${user.display_name}, ${user.email}`}>
      {me.email_confirmation_needed ? <ConfirmNotice email={user.email} /> : null}
      <SignOut />
      <Section title="Change password">
        <PasswordForm email={user.email} />
      </Section>
      <Section title="Delete account">
        <DeleteAccount />
      </Section>
    </Page>
  );
}
