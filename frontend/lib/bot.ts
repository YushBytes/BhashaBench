/**
 * What the "Connect a bot" form checks before anything is sent. The server
 * applies the same rules again; `tests/bot.test.mjs` reads the server's file
 * and fails if a bound here disagrees.
 *
 * Whether an address may be contacted is the server's decision, made when a
 * test starts: a browser cannot know what a name resolves to over there.
 */

export const MIN_KEY_CHARS = 16;
export const MAX_KEY_CHARS = 4096;
export const MAX_URL_CHARS = 2048;

export function linkProblem(raw: string): string | null {
  const value = raw.trim();
  if (!value) return "Enter your bot's link.";
  if (value.length > MAX_URL_CHARS) return `Use at most ${MAX_URL_CHARS} characters.`;
  if (/^wss?:\/\//i.test(value)) return "This is a voice bot's link. Only text bots can be tested for now.";
  if (!/^https?:\/\//i.test(value)) return "Start the link with https://";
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

export function keyProblem(key: string): string | null {
  if (!key) return "Enter your bot's API key.";
  if (/\s/.test(key)) return "An API key has no spaces.";
  if (key.length < MIN_KEY_CHARS) return `An API key has at least ${MIN_KEY_CHARS} characters.`;
  if (key.length > MAX_KEY_CHARS) return `Use at most ${MAX_KEY_CHARS} characters.`;
  return null;
}
