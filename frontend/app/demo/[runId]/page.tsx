import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Checks } from "@/components/tests/checks";
import { CaseBadge } from "@/components/tests/status";
import { Transcript } from "@/components/tests/transcript";
import { Page, PageSkeleton, linkClass } from "@/components/ui/primitives";
import { DEMO } from "@/lib/demo";
import { languageName } from "@/lib/format";

export const metadata = { title: "Example conversation" };

type Params = Promise<{ runId: string }>;

export default function DemoConversationPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Conversation params={params} />
    </Suspense>
  );
}

async function Conversation({ params }: { params: Params }) {
  const { runId } = await params;
  const { cases } = DEMO.test;
  const index = cases.findIndex((c) => c.run_id === runId);
  if (index < 0) notFound();
  const found = cases[index];
  const next = cases[index + 1];
  return (
    <Page
      back={{ href: "/demo", label: "Example result" }}
      title={found.title}
      lead={`${found.question} In ${languageName(found.language)}.`}
    >
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[17px]">
        <CaseBadge status={found.status} />
        {found.reason ? <span>{found.reason}</span> : null}
      </p>
      <Checks found={found} />
      <Transcript turns={DEMO.turns[runId]} language={found.language} />
      {next ? (
        <p className="mt-8 text-[15px]">
          <Link href={`/demo/${next.run_id}`} className={linkClass}>
            Next: {next.title}, {languageName(next.language)}
          </Link>
        </p>
      ) : null}
    </Page>
  );
}
