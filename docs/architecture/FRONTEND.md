# The frontend

A few pages around one action: **Test my bot**. Rebuilt on 2026-12-24; the
earlier 24-page workspace was removed because a user had to assemble a test by
hand to learn anything. What those screens did is still in the API.

## Pages

| Path | What it is for |
|------|----------------|
| `/` | Says what a user gets, with a real result from the practice bot, labelled as such |
| `/login`, `/signup` | Sign-up asks for name, email and password, and lands on Connect |
| `/forgot-password`, `/reset-password`, `/confirm-email` | The emailed links. The token sits after the `#`; confirming needs a click, because mail scanners open links |
| `/privacy` | What is stored, what a bot receives, and how to delete it. Keep it true |
| `/app` | My bots: each bot and its latest result |
| `/demo`, `/demo/[runId]` | One recorded test of the broken practice shop and its conversations, from `lib/demo-result.json`. Public, labelled as recorded, calls nothing |
| `/app/bots/connect` | Name, chatbot or voice bot, link, and a key if the bot needs one. **Connect** works out how a chatbot takes messages (`POST …/bot-integrations/detect`, then `lib/bot-format.ts` picks the parts) and asks only for what it could not tell. Under **Advanced settings**: an example message and reply, our format, where the key goes, an optional link to the booking list. `?bot=<id>` edits one |
| `/app/bots/[botId]` | One bot: its description, the sets of tests written for it, the ready-made tests and past results |
| `/app/bots/[botId]/profile` | Describe the bot, then check and correct what the AI understood |
| `/app/test-sets/[planId]` | The tests before they run. Change, reword or remove any, then start |
| `/app/tests/[testId]` | Progress, then the findings and every conversation, what changed since last time, and how to repeat it or look closer at a weak spot. Refreshes itself while the test runs |
| `/app/tests/[testId]/[runId]` | One conversation, word for word, what was checked with the words that prove it, and what a local AI model thinks of it when asked (`components/tests/opinion.tsx`). A voice test's conversation can also be played |
| `/app/settings` | Sign out, password, delete account; asks for an unconfirmed address to be confirmed |

Old addresses redirect to `/app` (`next.config.ts`).

A user has a workspace and a project without being shown either: sign-up
creates them, a new bot goes into the first project the user may edit, and
My bots lists every project they can see.

## Design

One light theme, one typeface (Host Grotesk), one accent. Tokens are in
`app/globals.css`.

- **Blue means an action, a link or focus**, never a result.
- **Green, red and amber are results**, always with a word beside them.
- Every text colour is at least 4.5:1 on its ground; field borders at least 3:1.
- Hindi carries `lang="hi"` and extra line height.
- A table is a table; a card is used for nothing.

## Rules

- **`lib/api/client.ts` is the only module that calls the API.** One `request`
  function owns the timeout, the error envelope and the query string. There is
  no mock mode and no fallback data: a failed call shows an error.
- **The browser calls only its own origin.** `/api/v1/*` is rewritten to
  `BACKEND_URL`, so the HttpOnly session cookie is first-party. `lib/api/server.ts`
  reads it for server components; no script can see it.
- **`lib/api/types.ts` is transcribed from the backend's schemas.** Never add a
  field the API does not return. An unknown query parameter is ignored, not
  refused.
- **"Not judged" is ours, "failed" is the bot's.** They never share a colour, a
  word or a count.
- **`cacheComponents` is on**, so `export const dynamic` is forbidden and data
  sits behind `<Suspense>`. The root layout keeps `instant = false` and
  `await connection()`, because the CSP nonce cannot exist in a prerendered
  page. Never add `'unsafe-inline'` to `script-src` ([SECURITY.md](SECURITY.md)).
- `min-w-0` on grid and flex children stops a wide table widening the page.

## Commands and tests

```bash
cd frontend
npm run dev               # development server
npm run typecheck         # next typegen && tsc --noEmit
npm run lint              # eslint
npm run build             # production build
npm test                  # node --test: lib/ units, and drift tests against the backend
npm run test:components   # vitest + jsdom + Testing Library
```

Check visuals against `next build` and `next start`: the development server
adds its own button and styles.
