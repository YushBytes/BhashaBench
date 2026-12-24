import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ createBot: vi.fn(), updateBot: vi.fn(), deleteBot: vi.fn(), startTest: vi.fn(), checkBot: vi.fn() }));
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
  message_format: null,
  facts: [],
  bookings_url: null,
  bookings_credential_hint: null,
  last_check: null,
};

/** The bot implements our format, so there is no example to paste. */
const ourFormat = (user: ReturnType<typeof userEvent.setup>) => user.click(screen.getByLabelText("In the BhashaBench format"));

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
    await ourFormat(user);
    await user.click(screen.getByLabelText("English"));
    await user.click(screen.getByLabelText("Hindi"));
    await user.click(go());
    for (const text of ["Give your bot a name.", "Enter your bot's link.", "Enter your bot's API key.", "Choose at least one language."]) {
      expect(screen.getByText(text)).toBeTruthy();
    }
    expect(api.createBot).not.toHaveBeenCalled();
  });

  it("tests a voice bot in English unless Hindi is chosen, at its wss:// link", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue({ ...bot, protocol: "ws_voice" });
    api.startTest.mockResolvedValue({ id: "t1" });
    render(<BotForm projectId="p1" packs={packs} />);
    await user.click(screen.getByLabelText(/^By voice/));
    expect((screen.getByLabelText("Hindi") as HTMLInputElement).checked).toBe(false);
    await fill(user);
    await user.click(go());
    expect(screen.getByText("A voice bot's link starts with wss://")).toBeTruthy();
    await user.clear(screen.getByLabelText("Link"));
    await user.type(screen.getByLabelText("Link"), "wss://bot.example.com/v1/voice");
    await user.click(go());
    expect(api.createBot.mock.calls[0][1]).toMatchObject({ protocol: "ws_voice", message_format: null, default_language: "en-IN" });
    expect(api.startTest).toHaveBeenCalledWith("b1", { pack: "appointment", languages: ["en-IN"] });
  });

  it("saves the bot, starts the test and opens it, from one click", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue(bot);
    api.startTest.mockResolvedValue({ id: "t1" });
    render(<BotForm projectId="p1" packs={packs} />);
    await ourFormat(user);
    await fill(user);
    await user.click(go());
    expect(api.createBot).toHaveBeenCalledWith("p1", {
      name: "Clinic bot",
      url: "https://bot.example.com",
      token: KEY,
      protocol: "http",
      message_format: null,
      facts: [],
      bookings_url: "",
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
    await ourFormat(user);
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
    expect(api.updateBot).toHaveBeenCalledWith("b1", {
      name: "Clinic bot",
      url: "https://bot.example.com",
      protocol: "http",
      message_format: null,
      facts: [],
      bookings_url: "",
    });
  });

  it("saves the questions the bot must get right, and explains a half-filled one", async () => {
    const user = userEvent.setup();
    const kept = { question: "When are you open?", answer: "9 AM, 6 PM" };
    api.updateBot.mockResolvedValue(bot);
    api.startTest.mockResolvedValue({ id: "t2" });
    render(<BotForm projectId="p1" packs={packs} bot={{ ...bot, facts: [kept] }} />);
    await user.click(screen.getByRole("button", { name: "Add a question" }));
    await user.type(screen.getAllByLabelText("Question")[1], "What does a visit cost?");
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(screen.getByText("Enter both the question and its right answer.")).toBeTruthy();
    expect(api.updateBot).not.toHaveBeenCalled();
    await user.type(screen.getAllByLabelText("Right answer")[1], "500");
    await user.click(screen.getByRole("button", { name: "Remove question 1" }));
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(api.updateBot.mock.calls[0][1].facts).toEqual([{ question: "What does a visit cost?", answer: "500" }]);
  });

  it("saves the booking list and its key, and removes them when the link is cleared", async () => {
    const user = userEvent.setup();
    api.updateBot.mockResolvedValue(bot);
    api.startTest.mockResolvedValue({ id: "t2" });
    render(<BotForm projectId="p1" packs={packs} bot={bot} />);
    const link = () => screen.getByLabelText("Link to your booking list (optional)");
    expect(screen.queryByLabelText("Booking list key (optional)")).toBeNull();
    await user.type(link(), "bot.example.com/bookings");
    await user.type(screen.getByLabelText("Booking list key (optional)"), "list-key");
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(screen.getByText("Start the link with https://")).toBeTruthy();
    expect(api.updateBot).not.toHaveBeenCalled();
    await user.clear(link());
    await user.type(link(), "https://bot.example.com/bookings");
    await user.type(screen.getByLabelText("Booking list key (optional)"), "list-key");
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(api.updateBot.mock.calls[0][1]).toMatchObject({
      bookings_url: "https://bot.example.com/bookings",
      bookings_token: "list-key",
    });
    cleanup();
    render(<BotForm projectId="p1" packs={packs} bot={{ ...bot, bookings_url: "https://bot.example.com/bookings" }} />);
    await user.clear(link());
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    const sent = api.updateBot.mock.calls[1][1];
    expect(sent.bookings_url).toBe("");
    expect(sent).not.toHaveProperty("bookings_token");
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

  describe("a bot with its own format", () => {
    const format = {
      example: { message: "Hello", conversation_id: "abc" },
      message_path: ["message"],
      reply_path: ["data", "reply"],
      session_path: ["conversation_id"],
      reply_session_path: ["data", "conversation_id"],
      key_in: "header",
      key_header: "X-API-Key",
    };

    async function describeBot(user: ReturnType<typeof userEvent.setup>) {
      await fill(user);
      await user.selectOptions(screen.getByLabelText("How does your bot take its API key?"), "header");
      await user.type(screen.getByLabelText("Header name"), "X-API-Key");
      await user.click(screen.getByLabelText("A message your bot accepts"));
      await user.paste(JSON.stringify(format.example));
      await user.click(screen.getByLabelText("A reply your bot sends back"));
      await user.paste('{"data": {"reply": "Hi", "conversation_id": "abc"}}');
    }

    it("asks for the examples before sending anything", async () => {
      const user = userEvent.setup();
      render(<BotForm projectId="p1" packs={packs} />);
      expect(screen.queryByText("Paste one message your bot accepts.")).toBeNull();
      await fill(user);
      await user.click(go());
      expect(screen.getByText("Paste one message your bot accepts.")).toBeTruthy();
      expect(screen.getByText("Paste one reply your bot sends back.")).toBeTruthy();
      expect(api.createBot).not.toHaveBeenCalled();
    });

    it("sends one message, shows the answer, and does not start a test", async () => {
      const user = userEvent.setup();
      const saved = { ...bot, protocol: "custom" as const };
      api.createBot.mockResolvedValue(saved);
      api.checkBot.mockResolvedValue({
        ok: true,
        integration: { ...saved, last_check: { outcome: "connected", message: "", detail: { reply: "Hi there" } } },
      });
      render(<BotForm projectId="p1" packs={packs} />);
      await describeBot(user);
      await user.click(screen.getByRole("button", { name: "Try it with one message" }));
      expect(await screen.findByText("Hi there")).toBeTruthy();
      expect(api.createBot).toHaveBeenCalledWith("p1", expect.objectContaining({ protocol: "custom", message_format: format }));
      expect(api.startTest).not.toHaveBeenCalled();
    });

    it("says why the bot could not be used, and forgets it once the form changes", async () => {
      const user = userEvent.setup();
      api.createBot.mockResolvedValue(bot);
      api.checkBot.mockResolvedValue({
        ok: false,
        integration: { ...bot, last_check: { outcome: "authentication_failed", message: "refused (401)", detail: {} } },
      });
      render(<BotForm projectId="p1" packs={packs} />);
      await describeBot(user);
      await user.click(screen.getByRole("button", { name: "Try it with one message" }));
      expect((await screen.findByRole("alert")).textContent).toContain("Your bot did not accept the key.");
      await user.type(screen.getByLabelText("Header name"), "2");
      expect(screen.queryByRole("alert")).toBeNull();
    });

    it("needs no key from a bot that has none", async () => {
      const user = userEvent.setup();
      api.createBot.mockResolvedValue(bot);
      api.startTest.mockResolvedValue({ id: "t1" });
      render(<BotForm projectId="p1" packs={packs} />);
      await describeBot(user);
      await user.selectOptions(screen.getByLabelText("How does your bot take its API key?"), "none");
      expect(screen.queryByLabelText("Bot API key")).toBeNull();
      await user.click(go());
      expect(api.createBot).toHaveBeenCalledWith(
        "p1",
        expect.objectContaining({ token: "", message_format: { ...format, key_in: "none", key_header: null } }),
      );
    });
  });
});
