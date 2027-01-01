import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ createBot: vi.fn(), updateBot: vi.fn(), deleteBot: vi.fn(), checkBot: vi.fn(), detectFormat: vi.fn() }));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { BotForm } from "@/components/bots/bot-form";
import { ApiError } from "@/lib/api/client";
import type { BotIntegration } from "@/lib/api/types";

const KEY = "a-real-looking-bot-key-1234";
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
  profile: null,
  bookings_url: null,
  bookings_credential_hint: null,
  last_check: null,
};

/** The bot implements our format, so there is no example to paste. */
const ourFormat = (user: ReturnType<typeof userEvent.setup>) => user.selectOptions(screen.getByLabelText("How does your bot take messages?"), "ours");

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Name"), "Clinic bot");
  await user.type(screen.getByLabelText("Link"), "https://bot.example.com");
  await user.type(screen.getByLabelText(/API key/, { selector: "input" }), KEY);
}
const go = () => screen.getByRole("button", { name: /^(Connect|Save and check the connection)$/ });

const answered = { ok: true, integration: bot };

describe("BotForm", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    api.checkBot.mockResolvedValue(answered);
  });
  afterEach(cleanup);

  it("explains every missing answer and sends nothing", async () => {
    const user = userEvent.setup();
    render(<BotForm projectId="p1" />);
    await ourFormat(user);
    await user.click(go());
    for (const text of ["Give your bot a name.", "Enter your bot's link.", "Enter your bot's API key."]) {
      expect(screen.getByText(text)).toBeTruthy();
    }
    expect(api.createBot).not.toHaveBeenCalled();
  });

  it("takes a voice bot only at its wss:// link", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue({ ...bot, protocol: "ws_voice" });
    render(<BotForm projectId="p1" />);
    await user.click(screen.getByLabelText(/^Voice bot/));
    await fill(user);
    await user.click(go());
    expect(screen.getByText("A voice bot's link starts with wss://")).toBeTruthy();
    await user.clear(screen.getByLabelText("Link"));
    await user.type(screen.getByLabelText("Link"), "wss://bot.example.com/v1/voice");
    await user.click(go());
    expect(api.createBot.mock.calls[0][1]).toMatchObject({ protocol: "ws_voice", message_format: null });
  });

  it("saves the bot, checks that it answers and opens its page, from one click", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue(bot);
    render(<BotForm projectId="p1" />);
    await ourFormat(user);
    await fill(user);
    await user.click(go());
    expect(api.createBot).toHaveBeenCalledWith("p1", {
      name: "Clinic bot",
      url: "https://bot.example.com",
      token: KEY,
      protocol: "http",
      message_format: null,
      bookings_url: "",
      default_language: "en-IN",
    });
    expect(api.checkBot).toHaveBeenCalledWith("b1");
    expect(router.push).toHaveBeenCalledWith("/app/bots/b1");
  });

  it("keeps the saved bot when it cannot be reached, so a retry does not add a second one", async () => {
    const user = userEvent.setup();
    api.createBot.mockResolvedValue(bot);
    api.updateBot.mockResolvedValue(bot);
    api.checkBot.mockRejectedValueOnce(new ApiError("too many checks: no answer", { kind: "http", status: 429 }));
    render(<BotForm projectId="p1" />);
    await ourFormat(user);
    await fill(user);
    await user.click(go());
    expect((await screen.findByRole("alert")).textContent).toBe("Too many checks: no answer.");
    await user.click(go());
    expect(api.createBot).toHaveBeenCalledTimes(1);
    expect(api.updateBot).toHaveBeenCalledTimes(1);
    expect(router.push).toHaveBeenCalledWith("/app/bots/b1");
  });

  it("keeps the stored key when the field is left empty", async () => {
    const user = userEvent.setup();
    api.updateBot.mockResolvedValue(bot);
    render(<BotForm projectId="p1" bot={bot} />);
    await user.click(screen.getByRole("button", { name: "Save and check the connection" }));
    expect(api.updateBot).toHaveBeenCalledWith("b1", {
      name: "Clinic bot",
      url: "https://bot.example.com",
      protocol: "http",
      message_format: null,
      bookings_url: "",
    });
  });

  it("saves the booking list and its key, and removes them when the link is cleared", async () => {
    const user = userEvent.setup();
    api.updateBot.mockResolvedValue(bot);
    render(<BotForm projectId="p1" bot={bot} />);
    const link = () => screen.getByLabelText("Link to your booking list (optional)");
    expect(screen.queryByLabelText("Booking list key (optional)")).toBeNull();
    await user.type(link(), "bot.example.com/bookings");
    await user.type(screen.getByLabelText("Booking list key (optional)"), "list-key");
    await user.click(screen.getByRole("button", { name: "Save and check the connection" }));
    expect(screen.getByText("Start the link with https://")).toBeTruthy();
    expect(api.updateBot).not.toHaveBeenCalled();
    await user.clear(link());
    await user.type(link(), "https://bot.example.com/bookings");
    await user.type(screen.getByLabelText("Booking list key (optional)"), "list-key");
    await user.click(screen.getByRole("button", { name: "Save and check the connection" }));
    expect(api.updateBot.mock.calls[0][1]).toMatchObject({
      bookings_url: "https://bot.example.com/bookings",
      bookings_token: "list-key",
    });
    cleanup();
    render(<BotForm projectId="p1" bot={{ ...bot, bookings_url: "https://bot.example.com/bookings" }} />);
    await user.clear(link());
    await user.click(screen.getByRole("button", { name: "Save and check the connection" }));
    const sent = api.updateBot.mock.calls[1][1];
    expect(sent.bookings_url).toBe("");
    expect(sent).not.toHaveProperty("bookings_token");
  });

  it("removes a bot only after a second click", async () => {
    const user = userEvent.setup();
    api.deleteBot.mockResolvedValue(undefined);
    render(<BotForm projectId="p1" bot={bot} mayDelete />);
    await user.click(screen.getByRole("button", { name: "Remove this bot" }));
    expect(api.deleteBot).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(api.deleteBot).toHaveBeenCalledWith("b1");
    expect(router.replace).toHaveBeenCalledWith("/app");
  });

  describe("a chatbot whose format we work out", () => {
    const found = {
      outcome: "connected",
      message: "",
      example: { messages: [{ role: "user", content: "Hello" }] },
      reply: { reply: "Hi, how can I help?" },
      key_in: "bearer",
      key_header: null,
    };

    it("needs a name, a link and a key, and no example", async () => {
      const user = userEvent.setup();
      api.detectFormat.mockResolvedValue(found);
      api.createBot.mockResolvedValue(bot);
      render(<BotForm projectId="p1" />);
      await fill(user);
      await user.click(go());
      expect(api.detectFormat).toHaveBeenCalledWith("p1", { url: "https://bot.example.com", token: KEY });
      expect(api.createBot.mock.calls[0][1]).toMatchObject({
        protocol: "custom",
        message_format: { example: found.example, message_path: ["messages", 0, "content"], reply_path: ["reply"], key_in: "bearer" },
      });
      expect(router.push).toHaveBeenCalledWith("/app/bots/b1");
    });

    it("asks when the bot gives no conversation ID, and saves nothing until then", async () => {
      const user = userEvent.setup();
      api.detectFormat.mockResolvedValue({ ...found, example: { message: "Hello" } });
      api.createBot.mockResolvedValue(bot);
      render(<BotForm projectId="p1" />);
      await fill(user);
      await user.click(go());
      expect((await screen.findByText(/it gave no conversation ID/)).textContent).toBeTruthy();
      expect(api.createBot).not.toHaveBeenCalled();
      await user.click(go()); // the owner says it is right as it is
      expect(api.createBot).toHaveBeenCalledTimes(1);
    });

    it("asks which part the customer sees when the reply does not show it", async () => {
      const user = userEvent.setup();
      api.detectFormat.mockResolvedValue({ ...found, reply: { mood: "calm", line: "Hi" } });
      render(<BotForm projectId="p1" />);
      await fill(user);
      await user.click(go());
      expect(await screen.findByText(/Tell us which part of its reply/)).toBeTruthy();
      expect(screen.getByLabelText("Which part does the customer see?")).toBeTruthy();
      expect(api.createBot).not.toHaveBeenCalled();
    });

    it.each([
      ["host_not_found", "No computer has the name in this link."],
      ["not_a_bot", "This link is not where your bot takes messages."],
      ["unknown_format", "could not work out how it takes messages"],
    ])("says what is wrong: %s", async (outcome, text) => {
      const user = userEvent.setup();
      api.detectFormat.mockResolvedValue({ ...found, outcome, example: null, reply: null });
      render(<BotForm projectId="p1" />);
      await fill(user);
      await user.click(go());
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain(text);
      expect(alert.textContent).not.toContain("https");
      expect(api.createBot).not.toHaveBeenCalled();
    });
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

    const describe = (user: ReturnType<typeof userEvent.setup>) =>
      user.selectOptions(screen.getByLabelText("How does your bot take messages?"), "describe");

    async function describeBot(user: ReturnType<typeof userEvent.setup>) {
      await describe(user);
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
      render(<BotForm projectId="p1" />);
      await describe(user);
      expect(screen.queryByText("Paste one message your bot accepts.")).toBeNull();
      await fill(user);
      await user.click(go());
      expect(screen.getByText("Paste one message your bot accepts.")).toBeTruthy();
      expect(screen.getByText("Paste one reply your bot sends back.")).toBeTruthy();
      expect(api.createBot).not.toHaveBeenCalled();
    });

    it("saves the format it worked out from the two examples", async () => {
      const user = userEvent.setup();
      api.createBot.mockResolvedValue(bot);
      render(<BotForm projectId="p1" />);
      await describeBot(user);
      await user.click(go());
      expect(api.createBot).toHaveBeenCalledWith("p1", expect.objectContaining({ protocol: "custom", message_format: format }));
    });

    it("says why the bot could not be used, and forgets it once the form changes", async () => {
      const user = userEvent.setup();
      api.createBot.mockResolvedValue(bot);
      api.checkBot.mockResolvedValue({
        ok: false,
        integration: { ...bot, last_check: { outcome: "authentication_failed", message: "refused (401)", detail: {} } },
      });
      render(<BotForm projectId="p1" />);
      await describeBot(user);
      await user.click(go());
      expect((await screen.findByRole("alert")).textContent).toContain("Your bot did not accept the key.");
      expect(router.push).not.toHaveBeenCalled();
      await user.type(screen.getByLabelText("Header name"), "2");
      expect(screen.queryByRole("alert")).toBeNull();
    });

    it("needs no key from a bot that has none", async () => {
      const user = userEvent.setup();
      api.createBot.mockResolvedValue(bot);
        render(<BotForm projectId="p1" />);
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
