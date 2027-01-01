import { notFound } from "next/navigation";
import { Suspense } from "react";

import { SetView } from "@/components/sets/set-view";
import { ErrorState, PageSkeleton } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";

export const metadata = { title: "Your tests" };

type Params = Promise<{ planId: string }>;

export default function TestSetPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <TestSet params={params} />
    </Suspense>
  );
}

async function TestSet({ params }: { params: Params }) {
  const { planId } = await params;
  let loaded;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    const plan = await api.plan(planId, options);
    const bot = await api.bot(plan.integration_id, options);
    loaded = { plan, bot, mayEdit: canEdit(projects.find((p) => p.id === bot.project_id)) };
  } catch (error) {
    signInAgainIfExpired(error);
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="These tests could not be loaded" detail={error.message} />;
  }
  return <SetView key={loaded.plan.id} initial={loaded.plan} botName={loaded.bot.name} voice={loaded.bot.protocol === "ws_voice"} mayEdit={loaded.mayEdit} />;
}
