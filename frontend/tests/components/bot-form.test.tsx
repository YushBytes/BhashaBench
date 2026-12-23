import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ createBot: vi.fn(), updateBot: vi.fn(), deleteBot: vi.fn(), startTest: vi.fn() }));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { BotForm } from "@/components/bots/bot-form";
import { ApiError } from "@/lib/api/client";
import type { BotIntegration, TestPack } from "@/lib/api/types";

const KEY = "a-real-looking-bot-key-1234";
const packs: TestPack[] = [
  { key: "appointment", version: 1, name: "Appointment booking", description: "", languages: ["en-IN", "hi-IN"], cases: [] },
];
const bot: BotIntegration = {
  id: "b1",
  project_id: "p1",
  name: "Clinic bot",
  protocol: "http",
  url: "https://bot.example.com",
  credential_hint: "…1234",
  default_language: "en-IN",
  check_status: "connected",
};

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Name"), "Clinic bot");
  await user.type(screen.getByLabelText("Link"), "https://bot.example.com");
  await user.type(screen.getByLabelText("Bot API key"), KEY);
}
const go = () => screen.getByRole("button", { name: "Test my bot" });

describe("BotForm", () => {
  beforeEach(() => vi.resetAllMocks());
  afterEach(cleanup);

  it("explains every missing answer and sends nothing", async () => {
    const user = userEvent.setup();
    render(<BotForm projectId="p1" packs={packs} />);
    await user.click(screen.getByLabelText("English"));
    await user.click(screen.getByLabelText("Hindi"));
    await user.click(go());
    for (const text of ["Give your bot a name.", "Enter your bot's link.", "Enter your bot's API key.", "Choose at least one language."]) {
      expect(screen.getByText(text)).toBeTruthy();
    }
    expect(api.createBot).not.toHaveBeenCalled();
  });

  it("saves the bot, starts the test and opens it, from one click", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue(bot);
    api.startTest.mockResolvedValue({ id: "t1" });
    render(<BotForm projectId="p1" packs={packs} />);
    await fill(user);
    await user.click(go());
    expect(api.createBot).toHaveBeenCalledWith("p1", {
      name: "Clinic bot",
      url: "https://bot.example.com",
      token: KEY,
      protocol: "http",
      default_language: "en-IN",
    });
    expect(api.startTest).toHaveBeenCalledWith("b1", { pack: "appointment", languages: ["en-IN", "hi-IN"] });
    expect(router.push).toHaveBeenCalledWith("/app/tests/t1");
  });

  it("keeps the saved bot when it cannot be reached, so a retry does not add a second one", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue(bot);
    api.updateBot.mockResolvedValue(bot);
    api.startTest.mockRejectedValueOnce(new ApiError("could not start the test: no answer", { kind: "http", status: 409 }));
    api.startTest.mockResolvedValueOnce({ id: "t1" });
    render(<BotForm projectId="p1" packs={packs} />);
    await fill(user);
    await user.click(go());
    expect((await screen.findByRole("alert")).textContent).toBe("Could not start the test: no answer.");
    await user.click(go());
    expect(api.createBot).toHaveBeenCalledTimes(1);
    expect(api.updateBot).toHaveBeenCalledTimes(1);
    expect(router.push).toHaveBeenCalledWith("/app/tests/t1");
  });

  it("keeps the stored key when the field is left empty", async () => {
    const user = userEvent.setup();
    api.updateBot.mockResolvedValue(bot);
    api.startTest.mockResolvedValue({ id: "t2" });
    render(<BotForm projectId="p1" packs={packs} bot={bot} />);
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(api.updateBot).toHaveBeenCalledWith("b1", { name: "Clinic bot", url: "https://bot.example.com" });
  });

  it("removes a bot only after a second click", async () => {
    const user = userEvent.setup();
    api.deleteBot.mockResolvedValue(undefined);
    render(<BotForm projectId="p1" packs={packs} bot={bot} mayDelete />);
    await user.click(screen.getByRole("button", { name: "Remove this bot" }));
    expect(api.deleteBot).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(api.deleteBot).toHaveBeenCalledWith("b1");
    expect(router.replace).toHaveBeenCalledWith("/app");
  });
});
