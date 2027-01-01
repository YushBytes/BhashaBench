import { notFound } from "next/navigation";
import { Suspense } from "react";

import { BotForm } from "@/components/bots/bot-form";
import { ErrorState, Notice, Page, PageSkeleton, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canDelete, canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";
import { GUIDE_URL } from "@/lib/bot";

export const metadata = { title: "Connect a bot" };

export default function ConnectPage({ searchParams }: { searchParams: Promise<{ bot?: string | string[] }> }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Connect searchParams={searchParams} />
    </Suspense>
  );
}

async function Connect({ searchParams }: { searchParams: Promise<{ bot?: string | string[] }> }) {
  const { bot: asked } = await searchParams;
  const botId = typeof asked === "string" ? asked : undefined;
  let loaded;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    const bot = botId ? await api.bot(botId, options) : undefined;
    const project = bot ? projects.find((p) => p.id === bot.project_id) : projects.find((p) => canEdit(p));
    loaded = { bot, project };
  } catch (error) {
    signInAgainIfExpired(error);
    // 422: the address holds something that is not a bot's id.
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="This page could not be loaded" detail={error.message} />;
  }
  const { bot, project } = loaded;

  return (
    <Page
      back={bot ? { href: `/app/bots/${bot.id}`, label: bot.name } : { href: "/app", label: "My bots" }}
      title={bot ? "Connection" : "Connect a bot"}
      lead={
        bot
          ? "We send your bot one message to check that it answers."
          : "Tell us where your bot answers. We send it a few short messages to work out how to talk to it. Next, you tell us what it does and we write its tests."
      }
    >
      {!canEdit(project) || !project ? (
        <Notice tone="warn">Your account can read results here but not change bots.</Notice>
      ) : (
        <BotForm projectId={project.id} bot={bot} mayDelete={canDelete(project)} />
      )}
      {bot ? null : (
        <p className="mt-10 max-w-prose border-t border-line pt-6 text-[15px] leading-relaxed text-text-2">
          Not sure what to paste? Send{" "}
          <a href={GUIDE_URL} target="_blank" rel="noreferrer" className={linkClass}>
            the connection guide
          </a>{" "}
          to whoever built your bot.
        </p>
      )}
    </Page>
  );
}
