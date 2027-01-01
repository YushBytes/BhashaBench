import type { BotTest, RunTurn } from "./api/types";
import recorded from "./demo-result.json";

/**
 * One real test, recorded on 31 December 2026 from the broken twin of the shop in
 * `backend/practice_bots`, whose replies a local AI model writes. Copied from the
 * API unedited; only the ids were made readable. Every page that shows it says
 * it is recorded.
 */
export const DEMO = recorded as { test: BotTest; turns: Record<string, RunTurn[]> };
