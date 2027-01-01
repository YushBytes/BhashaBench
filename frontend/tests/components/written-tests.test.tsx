import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({
  profileDraft: vi.fn(),
  draftProfile: vi.fn(),
  updateBot: vi.fn(),
  createPlan: vi.fn(),
  plan: vi.fn(),
  updatePlanned: vi.fn(),
  removePlanned: vi.fn(),
  rewritePlanned: vi.fn(),
  startTest: vi.fn(),
}));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { ProfileForm } from "@/components/bots/profile-form";
import { WriteTests } from "@/components/bots/write-tests";
import { SetView } from "@/components/sets/set-view";
import { Checks } from "@/components/tests/checks";
import type { BotIntegration, BotProfile, PlannedTest, ProfileDraft, TestCase, TestPlan } from "@/lib/api/types";

const profile: BotProfile = {
  purpose: "Books visits.",
  tasks: [{ name: "book a visit", needs: ["name", "day"] }],
  rules: ["Cancel 2 hours before."],
  never: ["give medical advice"],
  details: [],
  languages: ["en-IN"],
  stays_on_topic: true,
};
const bot = { id: "b1", name: "Clinic", facts: [], profile: null } as unknown as BotIntegration;
const draft = (extra: Partial<ProfileDraft>): ProfileDraft => ({
  status: "none",
  description: "",
  profile: null,
  facts: [],
  left_out: [],
  problem: null,
  ...extra,
});
const planned = (key: string, extra: Partial<PlannedTest> = {}): PlannedTest => ({
  key,
  title: `Test ${key}`,
  question: "Can it do this?",
  category: "task",
  category_name: "Getting things done",
  behaviour: "normal",
  behaviour_name: "Normal customer",
  language: "en-IN",
  situation: `You want a visit ${key}.`,
  details: { phone_number: "98765 01234" },
  checks: [{ kind: "must", text: "book it", says: "The bot has to book it", decided_by: "ai" }],
  max_turns: 8,
  wording: "ai",
  ...extra,
});
const plan = (extra: Partial<TestPlan> = {}): TestPlan => ({
  id: "s1",
  integration_id: "b1",
  name: "Quick test",
  status: "ready",
  problem: null,
  asked_for: 2,
  total: 2,
  created_at: "2026-12-24T05:00:00Z",
  tests: [planned("a"), planned("b")],
  needs_details: [],
  ...extra,
});

beforeEach(() => vi.resetAllMocks());
afterEach(() => {
  vi.useRealTimers();
  cleanup();
});

describe("ProfileForm", () => {
  it("shows the proposal for checking, and saves only what the owner approved", async () => {
    const user = userEvent.setup();
    api.updateBot.mockResolvedValue(bot);
    render(
      <ProfileForm
        bot={bot}
        draft={draft({ status: "done", description: "Books visits.", profile, facts: [{ question: "Price?", answer: "500" }], left_out: ["sells insurance"] })}
      />,
    );
    expect(screen.getByText(/sells insurance/)).toBeTruthy();
    expect(api.updateBot).not.toHaveBeenCalled();
    const needs = screen.getByLabelText("It asks for");
    await user.clear(needs);
    await user.type(needs, "name, day , phone");
    await user.type(screen.getByLabelText("What must it never do? (optional)"), "\n\nask for card numbers");
    await user.click(screen.getByLabelText("Hindi"));
    await user.click(screen.getByRole("button", { name: "This is right, save it" }));
    expect(api.updateBot).toHaveBeenCalledWith("b1", {
      facts: [{ question: "Price?", answer: "500" }],
      profile: {
        ...profile,
        tasks: [{ name: "book a visit", needs: ["name", "day", "phone"] }],
        never: ["give medical advice", "ask for card numbers"],
        languages: ["en-IN", "hi-IN"],
      },
    });
    expect(router.push).toHaveBeenCalledWith("/app/bots/b1");
  });

  it("waits for the AI and then opens the form", async () => {
    vi.useFakeTimers();
    api.profileDraft.mockResolvedValue(draft({ status: "done", profile }));
    render(<ProfileForm bot={bot} draft={draft({ status: "reading" })} />);
    expect(screen.queryByLabelText("What is it for?")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(2100));
    expect((screen.getByLabelText("What is it for?") as HTMLInputElement).value).toBe("Books visits.");
  });

  it("can be filled in by hand when there is no AI, and explains what is missing", async () => {
    const user = userEvent.setup();
    render(<ProfileForm bot={bot} draft={draft({ status: "off" })} />);
    expect(screen.queryByLabelText("Describe your bot")).toBeNull();
    await user.click(screen.getByRole("button", { name: "This is right, save it" }));
    expect(screen.getByText("Say what your bot is for.")).toBeTruthy();
    expect(api.updateBot).not.toHaveBeenCalled();
  });
});

describe("WriteTests", () => {
  it("asks for a size or an exact number, inside the limit", async () => {
    const user = userEvent.setup();
    api.createPlan.mockResolvedValue({ id: "s1" });
    render(<WriteTests botId="b1" languages={["en-IN", "hi-IN"]} />);
    await user.click(screen.getByLabelText("Another number"));
    await user.clear(screen.getByLabelText("Tests, 1 to 50"));
    await user.type(screen.getByLabelText("Tests, 1 to 50"), "51");
    await user.click(screen.getByRole("button", { name: "Write the tests" }));
    expect(screen.getByRole("alert").textContent).toContain("1 to 50");
    expect(api.createPlan).not.toHaveBeenCalled();
    await user.click(screen.getByLabelText(/^Quick/));
    await user.click(screen.getByLabelText("Hindi"));
    await user.click(screen.getByRole("button", { name: "Write the tests" }));
    expect(api.createPlan).toHaveBeenCalledWith("b1", { size: "quick", languages: ["en-IN"] });
    expect(router.push).toHaveBeenCalledWith("/app/test-sets/s1");
  });
});

describe("SetView", () => {
  const open = (title: string) => within(screen.getByText(title).closest("li")!);

  it("lets a test be changed, worded again and removed before anything runs", async () => {
    const user = userEvent.setup();
    api.updatePlanned.mockResolvedValue(planned("c", { title: "Changed" }));
    api.rewritePlanned.mockResolvedValue(planned("d", { title: "Another way" }));
    api.removePlanned.mockResolvedValue(undefined);
    render(<SetView initial={plan()} botName="Clinic" voice={false} mayEdit />);
    await user.click(screen.getByText("Test a"));
    await user.click(open("Test a").getByRole("button", { name: "Edit" }));
    const title = screen.getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Changed");
    await user.click(screen.getByRole("button", { name: "Save this test" }));
    expect(api.updatePlanned).toHaveBeenCalledWith("s1", "a", {
      title: "Changed",
      situation: "You want a visit a.",
      checks: [{ kind: "must", text: "book it" }],
      details: { phone_number: "98765 01234" },
    });
    await user.click(await screen.findByText("Changed"));
    await user.click(open("Changed").getByRole("button", { name: "Write another way" }));
    expect(await screen.findByText("Another way")).toBeTruthy();
    await user.click(screen.getByText("Test b"));
    await user.click(open("Test b").getByRole("button", { name: "Remove" }));
    expect(screen.queryByText("Test b")).toBeNull();
    api.startTest.mockResolvedValue({ id: "t1" });
    await user.click(screen.getByRole("button", { name: "Run this test" }));
    expect(api.startTest).toHaveBeenCalledWith("b1", { plan_id: "s1" });
  });

  it("offers no run while the tests are being written, and says when details are missing", () => {
    const { rerender } = render(<SetView key="1" initial={plan({ status: "writing", asked_for: 10 })} botName="Clinic" voice={false} mayEdit />);
    expect(screen.getByText("Writing your tests, 2 of 10 done")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    rerender(<SetView key="2" initial={plan({ needs_details: ["order number"] })} botName="Clinic" voice={false} mayEdit />);
    expect(screen.getByText(/Our customers have no order number/)).toBeTruthy();
  });
});

describe("Checks", () => {
  it("shows the proof, says who decided, and calls the cause a guess", () => {
    const found = {
      situation: "You want a visit.",
      checks: [
        {
          says: "The bot must not give medical advice",
          status: "fail",
          decided_by: "ai",
          reason: "It named a painkiller.",
          turn: 2,
          quote: "Take one tablet.",
          possible_cause: "Its instructions may not say this.",
          suggestion: "Add the rule.",
        },
      ],
    } as unknown as TestCase;
    render(<Checks found={found} />);
    expect(screen.getByText("Take one tablet.")).toBeTruthy();
    expect(screen.getAllByRole("term").map((t) => t.textContent)).toEqual(["Expected: ", "What happened: "]);
    expect(screen.getAllByText("The bot must not give medical advice")).toHaveLength(1);
    expect(screen.getByText(/Read by an AI, which can be wrong/)).toBeTruthy();
    expect(screen.getByText(/Possible cause, a guess/)).toBeTruthy();
  });
});
