import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ test: vi.fn(), stopTest: vi.fn(), startTest: vi.fn() }));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { TestView } from "@/components/tests/test-view";
import type { BotTest, CaseStatus } from "@/lib/api/types";

function row(id: string, status: CaseStatus) {
  return { run_id: id, case: id, title: `Case ${id}`, question: "Does it work?", language: "en-IN", status, reason: null };
}

function result(extra: Partial<BotTest> = {}): BotTest {
  return {
    id: "t1",
    project_id: "p1",
    integration_id: "b1",
    bot_name: "Clinic bot",
    pack: "appointment",
    pack_name: "Appointment booking",
    pack_version: 1,
    languages: ["en-IN"],
    status: "completed",
    created_at: "2026-12-24T05:00:00Z",
    finished_at: "2026-12-24T05:01:00Z",
    total: 3,
    passed: 1,
    failed: 1,
    unjudged: 1,
    findings: [
      { kind: "misunderstood", severity: "problem", title: "Did not understand the caller", detail: "It asked again.", run_ids: ["b"] },
    ],
    cases: [row("a", "passed"), row("b", "failed"), row("c", "unjudged")],
    reply_time: null,
    changes: null,
    voice: false,
    not_checked: ["Voice quality."],
    ...extra,
  };
}

describe("TestView", () => {
  beforeEach(() => vi.resetAllMocks());
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it("leaves conversations that could not be judged out of the score, and says so", () => {
    render(<TestView initial={result()} mayEdit />);
    expect(screen.getByText("Failed 1 of 2 conversations")).toBeTruthy();
    expect(screen.getByText(/1 conversation could not be judged/)).toBeTruthy();
    expect(screen.queryByText(/Usually replies in/)).toBeNull();
  });

  it("links each problem to the conversation that shows it", () => {
    render(<TestView initial={result()} mayEdit />);
    expect(screen.getByRole("link", { name: "Case b, English" }).getAttribute("href")).toBe("/app/tests/t1/b");
  });

  it("never calls an unjudged test a pass", () => {
    render(<TestView initial={result({ passed: 0, failed: 0, unjudged: 3, findings: [] })} mayEdit />);
    expect(screen.getByText("No conversation could be judged")).toBeTruthy();
  });

  it("does not present a stopped test as a full one", () => {
    const changes = { previous_test_id: "t0", previous_finished_at: null, fixed: [], broken: [] };
    render(<TestView initial={result({ status: "cancelled", passed: 2, failed: 0, findings: [], changes })} mayEdit />);
    expect(screen.getByText("Stopped early. Passed the 2 conversations that finished")).toBeTruthy();
    expect(screen.queryByText(/same results/)).toBeNull();
  });

  it("follows a running test until it finishes, then stops asking", async () => {
    vi.useFakeTimers();
    const running = result({ status: "running", passed: 0, failed: 0, unjudged: 0, findings: [], finished_at: null });
    api.test.mockResolvedValue(result({ passed: 3, failed: 0, unjudged: 0, findings: [] }));
    render(<TestView initial={running} mayEdit />);
    expect(screen.getByText(/0 of 3 conversations done/)).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(2100));
    expect(screen.getByText("Passed all 3 conversations")).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(api.test).toHaveBeenCalledTimes(1);
  });

  it("gives a reader no buttons that would be refused", () => {
    render(<TestView initial={result()} mayEdit={false} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
