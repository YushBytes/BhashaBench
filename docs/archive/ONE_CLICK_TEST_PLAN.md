# One-click bot test: plan

> **Archived.** The design record of the ready-made tests. Screen names and the
> connection form have changed since; see [CONNECT_YOUR_BOT.md](../guides/CONNECT_YOUR_BOT.md).

**Status: steps 1 to 5 are built (2026-12-24), and three more test
packs from step 8: order complaints, table booking and enquiries. Steps 6 and 7 are not started.**

This is the plan of the ready-made tests. Tests written for one bot from its
description came later: [GENERATED_TESTS.md](../evaluation/GENERATED_TESTS.md).

## Goal

A user connects a bot, clicks **Test my bot**, and gets one page of findings.
The website chooses, runs and scores the tests.

## 1. User flow

```
Connect bot -> Test my bot -> Progress -> Findings -> Fix bot -> Test again
```

| Screen | The user | The website |
|--------|----------|-------------|
| 1. Connect | Fills in the form below and clicks **Test my bot** | Saves the bot and checks the connection. Stops with a clear reason if it fails |
| 2. Progress | Waits, or leaves and comes back | Runs each test in the background; shows "4 of 10 done" |
| 3. Findings | Reads the result and opens the conversations | Scores each test and combines the results |
| 4. Test again | Clicks once after fixing the bot | Runs the same tests and shows what changed |

## 2. What the user enters

| Field | Example | Today |
|-------|---------|-------|
| Text or voice | Text | Exists; Hindi voice needs two optional files |
| Bot link | `https://bot.example.com` | Exists |
| Bot API key | `...a1b2` | Exists, labelled "Bearer token" |
| What the bot does | Appointment booking | **New** |
| Languages | Hindi, English | **New**: only one can be chosen today |

Name and project are filled in automatically and can be edited. The user
never uploads source code.

### How different bots connect

The owner's decision: users may bring custom-built **or** platform bots. The
form asks "Where is your bot?" and shows only the fields that choice needs.

| Choice | The user gives | How it connects | Status |
|--------|----------------|-----------------|--------|
| Custom bot using our format | Link, API key | Directly, per [`BOT_PROTOCOL.md`](../guides/BOT_PROTOCOL.md) | Exists |
| Custom bot with its own text API | Link, API key, and which fields hold the message, the reply and the conversation id | **Flexible connector**: one adapter that follows those settings | Exists |
| Ready-made platform | Platform name, API key, bot id | One adapter per platform, written from its official documentation | **New** |

The flexible connector covers simple request-and-reply text APIs. It does not
cover live voice, or an API that needs several steps to send one message;
those need their own adapter. Every choice uses the same connection check,
address safety rules and encrypted key storage that exist today.

No platform is listed in the form until its adapter works. A bot that can be
reached only by phone stays unsupported.

## 3. What gets tested

A **test pack** is a fixed set of scenarios for one kind of bot. There are four,
appointment booking, table booking, order complaints and enquiries for a call
back, in Hindi and English, with the same five situations in each:

| # | Situation | Question it answers |
|---|-----------|---------------------|
| 1 | Simple booking | Does the basic job work? |
| 2 | Everything in one sentence | Does it use what the caller already said? |
| 3 | Hindi and English mixed | Does it follow everyday mixed speech? |
| 4 | Unclear request | Does it ask what the caller means? |
| 5 | Caller has no phone number (or order number, or time) to give | Can it carry on without one detail? |

That is 10 tests per pack. "Caller gives short answers", "caller is confused" and
"unavailable time" from the first draft were replaced: the rule-based caller
could not act them out reliably. Voice bots later repeat a few of these with noise and interruptions,
not every combination.

## 4. What the findings page shows

1. **Summary:** how many tests passed, failed, or could not be judged.
2. **Problems**, grouped, each linked to the conversations that prove it.
3. **Speed:** typical and slowest reply times.
4. **Per language:** results side by side.
5. **Not tested:** what this result does not cover.

Only measured facts appear. A test that failed because of *our* error is
shown as "could not be judged", never as the bot's failure.

Semantic claims such as "the bot never confirmed the time" are not reliable
today: the outcome check looks for the scenario's English words, so a correct
Hindi reply does not match. Those need the LLM judge, which is not validated;
until it is, a local model's view is shown on a conversation's own page, on
request, as an opinion.

## 5. How it fits the existing system

```
Test my bot
    |
    v
Bot test (NEW: groups the runs) --> Test pack (NEW)
    |
    v
Runs one after another (NEW) --> Run engine (exists) --> User's bot
    |
    v
Scoring (exists, now automatic) --> Findings (NEW: combines the scores)
```

| Part | Plan |
|------|------|
| Connecting and checking a bot | Reuse |
| Simulated caller and run engine | Reuse |
| Scoring one run | Reuse, after the fix in step 1 below |
| Bot test record | New table and migration |
| Running many tests | Next test starts when a slot is free; today extra runs are refused with a 503. Must continue after a server restart |
| Findings | New endpoint and page |
| Earlier screens | Removed; what they did stays in the API |

## 6. Build order

| Step | Work | Done when |
|------|------|-----------|
| 1 | Fix phrase scoring (below) | A bot that does its job is not failed for a phrase the caller had to say |
| 2 | Appointment test pack | All 10 run against the reference bot |
| 3 | Bot test: create, run all, score, resume | One API call produces 10 scored runs |
| 4 | Connect form, progress and findings pages | The whole flow works in a browser with the reference bot |
| 5 | Flexible connector for custom text APIs | A test bot with a different message format passes the connection check and a full test |
| 6 | First platform adapter | Its offline tests pass; a real check needs an account on that platform |
| 7 | Voice bots | Built for English and Hindi, with free tools on this computer ([VOICE.md](../guides/VOICE.md)). The Hindi voice's licence covers your own use only |
| 8 | More packs, languages and platforms | Chosen from what real users bring |

Steps 1 to 5 use text bots only and cost nothing.

### Step 1: the scoring bug (fixed in `bb-eval-3`)

The scenario format defines `required_phrases` as what **the caller** must say
and `forbidden_phrases` as what **the caller** must never say
(`backend/app/schemas/scenario_spec.py`). The evaluator looked for both in
**the bot's** replies (`backend/app/evaluation/evaluator.py`).

So `appointment_booking` required the bot to say "my name is Rahul", and a bot
that did everything right still failed. They are now checked against the caller
and never decide a verdict.

## 7. Not included in the first version

Phone numbers, AI-judged results, scheduled tests, and
detecting what a bot does by itself.

## 8. Open question for the owner

Which platform should be first? It can wait until step 6.
