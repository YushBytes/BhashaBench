/**
 * The one locale every date is formatted in. Not the runtime's: the server
 * (Node) and the browser default to different locales, so a client component
 * would render "20 Nov" on the server and "Nov 20" in the browser, and React
 * rejects the hydration. The time zone is fixed for the same reason, and the
 * page says so.
 */
export const DISPLAY_LOCALE = "en-IN";
const TIME_ZONE = "Asia/Kolkata";

export function formatDate(value: string): string {
  return new Intl.DateTimeFormat(DISPLAY_LOCALE, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: TIME_ZONE,
  }).format(new Date(value));
}

export function formatDuration(ms: number): string {
  return ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} seconds`;
}

const LANGUAGE_NAMES = new Intl.DisplayNames(["en"], { type: "language" });

/** `hi-IN` reads as "Hindi". */
export function languageName(tag: string): string {
  return LANGUAGE_NAMES.of(tag.split("-")[0]) ?? tag;
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}
