/**
 * What the "Connect a bot" form checks before anything is sent. The server
 * applies the same rules again; `tests/bot.test.mjs` reads the server's file
 * and fails if a bound here disagrees.
 *
 * Whether an address may be contacted is the server's decision, made when a
 * test starts: a browser cannot know what a name resolves to over there.
 */

import type { BotTestSummary, CallCondition, StartTestBody } from "./api/types";

export const GUIDE_URL = "https://github.com/YushBytes/BhashaBench/blob/main/docs/CONNECT_YOUR_BOT.md";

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
  if (!voice && /^wss?:\/\//i.test(value)) return "This is a voice bot's link. Choose “By voice” above.";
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
