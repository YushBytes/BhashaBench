/**
 * What the "Connect a bot" form checks before anything is sent. The server
 * applies the same rules again; `tests/bot.test.mjs` reads the server's file
 * and fails if a bound here disagrees.
 *
 * Whether an address may be contacted is the server's decision, made when a
 * test starts: a browser cannot know what a name resolves to over there.
 */

import type { BotTestSummary, CallCondition, StartTestBody } from "./api/types";

export const GUIDE_URL = "https://github.com/YushBytes/BhashaBench/blob/main/docs/guides/CONNECT_YOUR_BOT.md";

export const MIN_KEY_CHARS = 16;
export const MAX_KEY_CHARS = 4096;
export const MAX_URL_CHARS = 2048;

/** The language every computer with the speech tools has. Hindi is an optional
 * extra there, and the server refuses it plainly when it is missing. */
export const VOICE_LANGUAGE = "en-IN";

export function linkProblem(raw: string, voice = false): string | null {
  const value = raw.trim();
  if (!value) return "Enter your bot's link.";
  if (value.length > MAX_URL_CHARS) return `Use at most ${MAX_URL_CHARS} characters.`;
  if (voice && !/^wss?:\/\//i.test(value)) return "A voice bot's link starts with wss://";
  if (!voice && /^wss?:\/\//i.test(value)) return "This is a voice bot's link. Choose “Voice bot” above.";
  if (!voice && !/^https?:\/\//i.test(value)) return "Start the link with https://";
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    return "This link is not complete.";
  }
  if (parsed.username || parsed.password) return "Remove the username or password from the link.";
  if (parsed.hash) return "Remove the # part from the end of the link.";
  return null;
}

const CHECK_FAILED: Record<string, [string, string]> = {
  authentication_failed: ["Your bot did not accept the key.", "Copy the key again. If your bot takes it in its own header, set that under Advanced settings."],
  host_not_found: ["No computer has the name in this link.", "Check the spelling, and that your bot is running."],
  not_a_bot: [
    "This link is not where your bot takes messages.",
    "It opens a web page, or nothing at all. You need the address your website's chat window sends messages to. Ask whoever built your bot.",
  ],
  unreachable: ["Nothing answered at this link.", "Check that your bot is running and that the port is right."],
  timeout: ["Your bot took too long to answer.", "Try again. Some bots are slow the first time."],
  session_rejected: ["Your bot answered, but refused to start a conversation.", ""],
  unknown_format: [
    "Your bot is there, but we could not work out how it takes messages.",
    "Paste one example message and its reply above. Your bot's documentation has them.",
  ],
  protocol_error: ["Your bot answered, but we could not read its reply.", "Check the example message and reply under Advanced settings."],
};

/** Why a bot could not be used and what to do about it. `detail` is the server's own words. */
export function checkProblem(outcome: string | undefined, detail: string, link: string): { title: string; help: string; detail: string } {
  if (outcome === "target_refused") {
    const title = "We are not allowed to contact this address.";
    if (/^\w+:\/\/(localhost|127\.|\[::1\])/i.test(link.trim())) {
      return {
        title,
        help: "“localhost” means the computer or container BhashaBench itself runs in. If BhashaBench runs in Docker and your bot runs on this same computer, write host.docker.internal instead of localhost.",
        detail: "",
      };
    }
    if (/plain http/.test(detail)) return { title, help: "Use the https:// link, so your key is not sent unprotected.", detail: "" };
    return { title, help: "It is a private or reserved address.", detail };
  }
  const [title, help] = CHECK_FAILED[outcome ?? ""] ?? ["The bot could not be reached.", ""];
  return { title, help, detail: ["unknown_format", "protocol_error", "session_rejected"].includes(outcome ?? "") ? detail : "" };
}

/** A bot with its own format has whatever key its owner chose, so `min` is 1. */
export function keyProblem(key: string, min = MIN_KEY_CHARS): string | null {
  if (!key) return "Enter your bot's API key.";
  if (/\s/.test(key)) return "An API key has no spaces.";
  if (key.length < min) return `An API key has at least ${min} characters.`;
  if (key.length > MAX_KEY_CHARS) return `Use at most ${MAX_KEY_CHARS} characters.`;
  return null;
}

export const CONDITIONS: Record<CallCondition, string> = {
  clean: "Clear line",
  phone_line: "Phone-quality line",
  noisy_line: "Noisy line",
  fast_speech: "Customer speaks fast",
  slow_speech: "Customer speaks slowly",
};

/** Tests written for a bot are repeated exactly; a pack is run as it is now. */
export function again(test: Pick<BotTestSummary, "id" | "pack" | "languages">): StartTestBody {
  return test.pack === "custom" ? { retest_of: test.id } : { pack: test.pack, languages: test.languages };
}
