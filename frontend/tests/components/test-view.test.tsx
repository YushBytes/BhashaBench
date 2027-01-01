import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ test: vi.fn(), stopTest: vi.fn(), startTest: vi.fn() }));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { TestView } from "@/components/tests/test-view";
import type { BotTest, CaseStatus, TestCase } from "@/lib/api/types";

function row(id: string, status: CaseStatus, extra: Partial<TestCase> = {}): TestCase {
  return { run_id: id, case: id, title: `Case ${id}`, question: "Does it work?", language: "en-IN", status, reason: null,
    severity: null, category: null, category_name: null, behaviour_name: null, situation: null, checks: [], ...extra };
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
    inconclusive: 0,
    plan_id: null,
    retest_of: null,
    condition: "clean" as const,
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

  it("puts what was expected beside what the bot said, under each problem", () => {
    const check = (status: "pass" | "fail", says: string, quote: string | null) => ({
      says, status, quote, decided_by: "rule" as const, reason: "No reply has it.", turn: 1, possible_cause: null, suggestion: null,
    });
    const b = row("b", "failed", { category: "fact", checks: [check("pass", "Be kind", null), check("fail", "The right answer: 500", "It costs 700.")] });
    render(<TestView initial={result({ cases: [b] })} mayEdit />);
    expect(screen.getByText("The right answer: 500")).toBeTruthy();
    expect(screen.getByText("It costs 700.")).toBeTruthy();
    expect(screen.queryByText("Be kind")).toBeNull();
  });

  it("names the conversations that changed since the last test", () => {
    const changes = { previous_test_id: "t0", previous_finished_at: null, previous_condition: "clean" as const, fixed: ["a"], broken: ["b"], same: 3, passed_before: 1, passed_now: 1, typical_ms_before: null };
    render(<TestView initial={result({ changes, findings: [] })} mayEdit />);
    const rows = screen.getByText("What changed since the last test").parentElement!.querySelectorAll("li");
    expect([...rows].map((r) => r.textContent)).toEqual(["Case b, EnglishNewly failing", "Case a, EnglishFixed"]);
  });

  it("never calls an unjudged test a pass", () => {
    render(<TestView initial={result({ passed: 0, failed: 0, unjudged: 3, findings: [] })} mayEdit />);
    expect(screen.getByText("No conversation could be judged")).toBeTruthy();
  });

  it("does not present a stopped test as a full one", () => {
    const changes = { previous_test_id: "t0", previous_finished_at: null, previous_condition: "clean" as const, fixed: [], broken: [], same: 0, passed_before: 0, passed_now: 0, typical_ms_before: null };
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

  it("shows how each part did, the worst first, and counts only what was judged", () => {
    const written = (id: string, status: CaseStatus, category: string) => row(id, status, { category, category_name: `Part ${category}` });
    const cases = [written("a", "passed", "x"), written("b", "failed", "y"), written("c", "inconclusive", "y"), written("d", "passed", "y")];
    render(<TestView initial={result({ pack: "custom", cases, total: 4, passed: 2, failed: 1, unjudged: 0, inconclusive: 1 })} mayEdit />);
    const parts = screen.getAllByRole("definition").map((d) => d.textContent);
    expect(parts).toEqual(["1 of 2 passed", "1 of 1 passed"]);
    expect(screen.getByText(/1 conversation ended without a clear yes or no/)).toBeTruthy();
  });

  it("repeats exactly the same conversations, or only those that did not pass", async () => {
    const user = userEvent.setup();
    api.startTest.mockResolvedValue({ id: "t2" });
    render(<TestView initial={result({ pack: "custom" })} mayEdit />);
    await user.click(screen.getByRole("button", { name: "Test only what did not pass" }));
    expect(api.startTest).toHaveBeenLastCalledWith("b1", { retest_of: "t1", only_not_passed: true });
    await user.click(screen.getByRole("button", { name: "Test again" }));
    expect(api.startTest).toHaveBeenLastCalledWith("b1", { retest_of: "t1" });
  });

  it("offers a voice bot another kind of call, and says which one was compared", async () => {
    const user = userEvent.setup();
    api.startTest.mockResolvedValue({ id: "t2" });
    const changes = { previous_test_id: "t0", previous_finished_at: null, previous_condition: "clean" as const, fixed: [], broken: [], same: 0, passed_before: 0, passed_now: 0, typical_ms_before: null };
    render(<TestView initial={result({ pack: "custom", voice: true, condition: "noisy_line", changes })} mayEdit />);
    expect(screen.getByText(/\(clear line\)/)).toBeTruthy();
    const line = screen.getByRole("combobox", { name: "How the call sounds" });
    expect((line as HTMLSelectElement).value).toBe("noisy_line");
    await user.selectOptions(line, "Customer speaks fast");
    await user.click(screen.getByRole("button", { name: "Test again" }));
    expect(api.startTest).toHaveBeenLastCalledWith("b1", { retest_of: "t1", condition: "fast_speech" });
  });
});
