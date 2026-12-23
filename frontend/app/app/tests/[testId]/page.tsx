import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { TestView } from "@/components/tests/test-view";
import { ErrorState, PageSkeleton, Section, linkClass } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api/client";
import { canEdit, loadContext } from "@/lib/api/context";
import { signInAgainIfExpired } from "@/lib/api/server";
import { formatDate, plural } from "@/lib/format";

export const metadata = { title: "Test results" };

type Params = Promise<{ testId: string }>;

export default function TestPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Test params={params} />
    </Suspense>
  );
}

async function Test({ params }: { params: Params }) {
  const { testId } = await params;
  let loaded;
  try {
    const { auth, projects } = await loadContext();
    const options = { cache: "no-store" as const, headers: auth };
    const test = await api.test(testId, options);
    const others = test.integration_id
      ? await api.tests(test.project_id, { ...options, query: { integration_id: test.integration_id } })
      : [];
    loaded = {
      test,
      others: others.filter((t) => t.id !== test.id && t.status !== "running"),
      mayEdit: canEdit(projects.find((p) => p.id === test.project_id)),
    };
  } catch (error) {
    signInAgainIfExpired(error);
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="This test could not be loaded" detail={error.message} />;
  }
  const { test, others, mayEdit } = loaded;

  return (
    <>
      <TestView key={test.id} initial={test} mayEdit={mayEdit} />
      {others.length > 0 ? (
        <Section title="Other tests of this bot">
          <ul className="space-y-2 text-[15px]">
            {others.map((other) => (
              <li key={other.id}>
                <Link href={`/app/tests/${other.id}`} className={linkClass}>
                  {formatDate(other.created_at)}
                </Link>
                <span className="text-text-2">
                  {other.status === "cancelled" ? ", stopped early" : ""}, {other.passed} of{" "}
                  {plural(other.passed + other.failed, "conversation")} passed
                </span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </>
  );
}
