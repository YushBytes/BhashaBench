import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ProfileForm } from "@/components/bots/profile-form";
import { ErrorState, Notice, Page, PageSkeleton } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";

export const metadata = { title: "What your bot does" };

type Params = Promise<{ botId: string }>;

export default function ProfilePage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Profile params={params} />
    </Suspense>
  );
}

async function Profile({ params }: { params: Params }) {
  const { botId } = await params;
  let loaded;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    const [bot, draft] = await Promise.all([api.bot(botId, options), api.profileDraft(botId, options)]);
    loaded = { bot, draft, mayEdit: canEdit(projects.find((p) => p.id === bot.project_id)) };
  } catch (error) {
    signInAgainIfExpired(error);
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="This page could not be loaded" detail={error.message} />;
  }
  const { bot, draft, mayEdit } = loaded;
  return (
    <Page
      back={{ href: `/app/bots/${bot.id}`, label: bot.name }}
      title="What your bot does"
      lead="Tell us in your own words. An AI sorts it into a form for you to check, and we write tests from what you approve."
    >
      {mayEdit ? <ProfileForm bot={bot} draft={draft} /> : <Notice tone="warn">Your account can read results here but not change bots.</Notice>}
    </Page>
  );
}
