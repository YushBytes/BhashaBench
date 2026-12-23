import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ askOpinion: vi.fn() }));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { Opinion } from "@/components/tests/opinion";
import type { Opinion as OpinionData } from "@/lib/api/types";

const opinion = (status: OpinionData["status"], extra: Partial<OpinionData> = {}): OpinionData => ({
  status,
  model: null,
  problem: null,
  judgements: [],
  ...extra,
});

describe("Opinion", () => {
  beforeEach(() => vi.resetAllMocks());
  afterEach(cleanup);

  it("is not on the page when the server has it switched off, or to someone who may only read", () => {
    const { container, rerender } = render(<Opinion runId="r1" opinion={opinion("off")} mayAsk />);
    expect(container.textContent).toBe("");
    rerender(<Opinion runId="r1" opinion={opinion("none")} mayAsk={false} />);
    expect(container.textContent).toBe("");
  });

  it("asks once and then waits", async () => {
    api.askOpinion.mockResolvedValue(opinion("reading"));
    const { rerender } = render(<Opinion runId="r1" opinion={opinion("none")} mayAsk />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Ask the AI" }));
    expect(api.askOpinion).toHaveBeenCalledWith("r1");
    expect(router.refresh).toHaveBeenCalled();
    rerender(<Opinion runId="r1" opinion={opinion("reading")} mayAsk />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("Reading the conversation");
  });

  it("shows each answer in words, and that it is unproven", () => {
    const judgements = [{ question: "Was the bot polite?", answer: "fail" as const, reason: "It said hurry up.", turns: [1] }];
    render(<Opinion runId="r1" opinion={opinion("done", { model: "m:4b", judgements })} mayAsk={false} />);
    expect(screen.getByText("No.")).toBeTruthy();
    expect(screen.getByText(/It said hurry up/)).toBeTruthy();
    expect(screen.getByText(/Nobody has measured yet/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says what went wrong and offers another try", () => {
    render(<Opinion runId="r1" opinion={opinion("failed", { problem: "Ollama is not running on this computer." })} mayAsk />);
    expect(screen.getByText("Ollama is not running on this computer.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask again" })).toBeTruthy();
  });
});
