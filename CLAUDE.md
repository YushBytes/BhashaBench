# CLAUDE.md

Guidance for AI coding agents working in this repository. Read this before
making changes.

## What this project is

BhashaBench is an automated testing and benchmarking platform for
Indian-language voice bots. It is being built in **15 controlled phases**; see
`docs/DEVELOPMENT_ROADMAP.md`.

**The original 15-phase plan is in force.** Phase 0 (baseline and defect
remediation) is complete: approved by the owner, pushed, and green in CI.
A closing audit of Phase 1 on 2026-11-15 found its criteria met with no new
work. Current progress and the next task are in
`docs/EXECUTION_CHECKPOINT.md`.

| # | Phase | Status |
|---|-------|--------|
| 0 | Baseline & defect remediation | ✅ Complete |
| 1 | Project foundation | ✅ Complete |
| 2 | Database & scenario engine | ✅ Complete |
| 3 | Scenario library & tooling | ✅ Complete |
| 4 | Speech to text (Gnani Prisma) | ✅ Complete (batch live-verified; streaming not live-verified) |
| 5 | Text to speech (Gnani Timbre) | ✅ Complete (batch; streaming not implemented) |
| 6 | AI caller simulation — Evon | 🟡 Partial — rule engine delivered; Sarvam LLM caller implemented and tested offline, live calls not authorised or verified; Evon blocked |
| 7 | Audio degradation engine | ✅ Complete (synthetic noise; no recorded noise beds) |
| 8 | Telephony integration | 🟡 Partial — provider abstraction, guardrails, signed webhooks and a mocked provider; no real call placed or authorised |
| 9 | Real-time conversation engine | ✅ Complete (streaming turn-taking and recovery verified against the reference bot; STT/TTS still per utterance; energy VAD) |
| 10 | Recording & transcription | ✅ Complete (local filesystem storage; recordings assembled from turn audio, not captured live) |
| 11 | Evaluation & judge engine | ✅ Complete (deterministic; LLM judge only as an opinion from a local model, not validated against human labels) |
| 12 | Reporting & analytics backend | ✅ Complete (comparison, regression, aggregates, export; signed artefact URLs moved to Phase 10; no PDF) |
| 13 | Frontend dashboard | ✅ Complete (rebuilt 2026-12-24 around "Test my bot"; the earlier workspace, authoring and analytics screens were removed and remain in the API) |
| 14 | CI/CD & safety | ✅ Complete (auth, tenancy, rate limits, headers, dependency and secret scanning, regression gate; no nightly run) |
| 15 | Production readiness & competition demo | 🟡 Partial — production images, compose, startup refusals, backup/restore (rehearsed locally), a priced plan, and a zero-cost local stack verified end to end; not publicly deployed, no week unattended |

The competition renumbered phases in flight. The roadmap's mapping table
translates; historical reports keep the numbering they were written in.
**Phase numbers in this file are the original ones** — for example,
telephony is Phase 8, the real-time engine Phase 9, evaluation Phase 11.

## The two rules that matter most

1. **Never claim something works when it does not.** If a subsystem is not
   implemented, report it as `degraded`/`unavailable`/`planned` **with a
   reason** — never as healthy, and never with fabricated data. The frontend
   renders no sample analytics for exactly this reason.
2. **Never commit a secret.** `.env` is git-ignored. Credentials belong in a
   local `.env` or in GitHub Environments — never in a tracked file, never in
   `.env.example`, never in a log line or an API response.

## Phase discipline

**Standing owner authorisation (2026-11-16).** The owner has authorised
continuous execution of every remaining phase, in the order recorded in
`docs/EXECUTION_CHECKPOINT.md`, without a review stop between phases. The
checkpoint is the resume point: read it, verify Git against it, and continue
from its "next task". Phases still close honestly: a phase is complete only
when its exit criteria are met and verified, and a phase whose exit criteria
need a live call (6) or a real telephone call (8) stays 🟡 however much code
exists.

What that authorisation does **not** cover, and never implies:

- **No live provider call.** No Sarvam, Gnani or telephony request, in tests,
  CI or by hand. `LIVE_CALLS_AUTHORISED` stays `False`.
- **No spending.** No paid infrastructure, domain, subscription, credits or
  telephone number. Deployment is prepared; anything that costs money is
  written down with its price and left for the owner.
- **No `.env` access.** Never read, print or edit it.

**The frontend freeze is lifted** for building the approved BhashaBench
interface (Phase 13); the owner's visual reference is a premium minimal
black-and-white system with electric-blue accents. Every control must call a
real endpoint, and the API-client rules below still hold.

**Telephony (Phase 8) is built against a provider abstraction and a mocked
provider only** (`app/telephony/`, `docs/TELEPHONY.md`). No route places a
call, the bot's number is stored masked, and the webhook's credential is
the signature over the raw body. Do not set `CallSession`'s `DIALING`, `NO_ANSWER` or `BUSY`
from an offline simulation: only a telephony provider's own event may set
them, so a mocked call is labelled mocked in its evidence.

**Do not add a Gnani Evon client, and do not invent its endpoints or
credentials.** Phase 6's feasibility gate established that no Gnani
text-generation endpoint is published and that the released model has no
hosted inference provider, so there is nothing to cite. Phase 6 therefore
ships a deterministic rule engine, named for what it is. Two things that must
stay true: `evon` is not a registered caller provider (configuring it fails
with an error explaining why), and no code claims Evon is integrated. Do not
add a stub adapter that raises — that advertises Evon as a configurable
option, which is the dishonesty the rule exists to prevent.

Phases 4 and 5 added the Gnani **Prisma** (speech-to-text) and **Timbre**
(text-to-speech) adapters. Every constant either sends is transcribed from the
vendor's published documentation into `prisma_contract.py` or
`timbre_contract.py`. **Never add a provider constant you cannot cite.** Where the vendor's documentation is silent or
self-contradictory, the honest record goes in `DOCUMENTATION_GAPS` and the
capability is declared unsupported — three of Prisma's four output modes are
unsupported for exactly this reason, because their literal wire values are
never quoted.

Phase 6 is the first thing to write to `TestRun`, `CallSession` and
`ConversationTurn`, and it reuses them exactly as Phase 2 shaped them: one
conversation is a `CallSession`, one utterance a `ConversationTurn`, and the
caller's own state lives in the existing JSONB columns under a `caller`
namespace so Phase 8's telephony metadata can share the column. **Phase 6
adds no table and no migration** — keep it that way unless a real column is
needed, and run `alembic check`.

No call is placed, so a conversation opens as `IN_PROGRESS`, never `PENDING`;
`DIALING`, `NO_ANSWER` and `BUSY` are telephony states an offline simulation
must not claim.

Phase 4 still persists no transcript of its own: deciding which turn a loose
transcript belongs to is orchestration (Phase 9). Since Phase 14 the
transcription and speech endpoints read the caller's session, so they need
PostgreSQL like everything else that is not public.

## Architecture rules

### Layering (backend)

```
api/           HTTP only: routing, status codes, request/response shaping
services/      business rules; raise domain errors, never HTTPException
repositories/  every SQL statement; take an explicit Session, never commit
models/        SQLAlchemy ORM
schemas/       Pydantic request/response and the scenario specification
db/            engine, session, declarative base
transcription/ the speech-to-text subsystem (Phase 4):
               models, errors, audio, retry, redaction, registry, base
transcription/providers/
               one adapter per vendor - the ONLY place a vendor's wire
               format may appear
speech/        the text-to-speech subsystem (Phase 5), same shape.
               Reuses transcription/{redaction,retry,audio} rather than
               copying them; promote those three to a shared package when a
               third provider family arrives.
speech/providers/
               one adapter per vendor, same rule
caller/        the caller engine (Phase 6): state machine, transcript
               analysis, decision validation, orchestration, artefacts
caller/providers/
               one caller strategy per module: the rule engine, and the
               model-backed strategy that wraps an LlmClient. There is no
               Evon adapter and adding a non-functional one is forbidden
caller/llm/    vendor-neutral LLM types, prompt, parsing, pricing, the live
               gate and the spending ledger. Names no vendor
caller/llm/clients/
               one LLM client per vendor - the ONLY place its wire format
               may appear. Sarvam, offline-tested only, and Ollama, which
               is local, free and used for AI opinions
generation/    tests written for one bot: description to profile, profile to
               tests, the wording
evaluation/    the evaluation engine (Phase 11): normalisation, error
               rates, the metric registry. Deterministic; calls nothing,
               except `checks.py`, which asks the local model
voice_service/ (beside app/) speaking and listening as a separate local program;
               the `local` providers are its only clients in app/
telephony/     telephony (Phase 8): E.164 numbers, guardrails, the
               provider contract, status rules, our own webhook signature
               scheme, and a MOCK provider only. No vendor adapter
storage/       blob storage (Phase 10): the BlobStore contract, key
               validation, the local filesystem adapter. `local` is the
               only backend; anything else is refused at startup
pipeline/      the end-to-end voice pipeline (Phase 7): run engine, audio
               degradation, execution modes, artefact records
pipeline/bots/ one bot adapter per module. `http` and `custom` carry text and
               never audio; `custom` follows the bot's own `message_format`
               and exists only for a connected bot. Neither is the default
```

- Route handlers stay thin. No `select()` in a route, no HTTP concepts in a
  service.
- Repository functions **never commit**. The service owns the transaction
  boundary.
- Services raise `NotFoundError` / `ConflictError` from
  `app/services/errors.py`. The exception handlers in `app/main.py` are the
  single place that maps a domain failure to an HTTP status.

### The language catalogue

`app/core/languages.py` is the **single source of truth** for supported
languages. The scenario schema, the search filters, the CLI and
`GET /api/v1/languages` all read from it. Do not hardcode a language list
anywhere else, and do not add a language without its endonym, ISO 15924 script
and POSIX locale.

`validate_tag` checks shape before membership, so `hi_IN` fails as malformed
while `fr-FR` fails as unsupported with the full supported list. Those are
different mistakes and deserve different messages.

A third mistake arrived with Phase 4: a tag that *is* in the catalogue and
that the selected provider cannot transcribe. Prisma covers ten of the
thirteen, so Urdu, Odia and Assamese are authorable and not transcribable.
`app.transcription.errors.UnsupportedLanguageError` is deliberately a
different class from the catalogue's, and the message says *by the provider* -
conflating them sends a developer looking for a typo that is not there. Never
substitute a neighbouring language.

### The provider boundary

Nothing above `app/transcription/providers/` may import a vendor module or
mention a vendor field name. The service layer has never heard of
`audio_file` or `detected_language_code`. That boundary is what lets Phase 11
benchmark a second engine without touching the evaluation code.

Adding a provider means writing an adapter, declaring a
`ProviderCapabilities`, and adding one entry to `_FACTORIES` in
`registry.py`. There is no plugin discovery on purpose: "which engine produced
this score?" must be answerable by reading the source.

**Optional means optional.** `confidence`, `segments` and word timings stay
`None` unless the provider genuinely returns them. Prisma's documented schema
has none of the three. Defaulting `confidence` to `1.0` would read as "the
model was certain" rather than "the provider does not report this", and every
metric built on it would be fiction. The same applies to streaming: Prisma
emits no interim results, so its adapter never emits `PartialTranscript` and
declares `supports_partial_results = False`.

**Streaming is never retried automatically.** The audio has already been
consumed from a one-shot iterator by the time a failure is known, so a retry
would transcribe a tail and present it as the whole utterance. The retry
decision belongs to whoever still holds the audio.

**The fake provider is refused when `APP_ENV=production`.** It returns
scripted transcripts; publishing those as measurements is precisely what rule
one forbids.

**A provider closes only a client it created.** `get_service_factory` builds a
new provider per request, so `get_transcription_service` is a `yield`
dependency that closes it in a `finally` - the same shape as `get_db`. A
client passed in via `client=` belongs to its injector and is left open. If you
ever make the provider process-wide, move the close into the lifespan and
delete the per-request one; do not do both.

**Report only what the bytes establish.** A synthesis result's
`sample_rate_hz`, `channels` and `duration_seconds` are read from the returned
audio, never copied from the request - and the requested rate is kept alongside
so a provider that ignored it is visible. For a container we cannot inspect
without a decoder (MP3, OGG) they stay `None`, and the API omits the header
rather than echoing the request back as if it were a measurement.

**A WAV with `0xFFFFFFFF` size fields is valid, not truncated.** That is the
convention for a writer that does not know the final length, and Timbre uses it
for every utterance. `app/transcription/audio.py` treats the sentinel as
"length unknown" and measures from the bytes present, while still rejecting a
*plausible* declared length with bytes missing. Do not collapse those two cases
again - the first live call was what found it, because the stdlib `wave` writer
always back-fills the true length and so no fixture ever has that header.

**Live provider tests are function-scoped and disable keep-alive.** Each drives
its own `asyncio.run`, which closes its loop; a pooled connection outliving
that loop fails the *next* test with `RuntimeError: Event loop is closed`, and
an orphaned socket reaches pytest as `PytestUnraisableExceptionWarning`, which
`filterwarnings = ["error"]` turns into a failing exit code even when the test
passed. Both have happened. Keep one provider per test.

### The caller engine

Full design in `docs/CALLER.md`. Six rules that are easy to break:

**Rule order is the design.** `app/caller/providers/deterministic.py`
evaluates rules top to bottom, first match wins, and the order encodes
priority. A refusal is handled before a question, because a bot that says "I
cannot help, what is your number?" has refused and that is the finding worth
recording. More subtly, `caller.confirmed_close` must stay **above**
`bot.asked_for_identifier`, `bot.asked_unknown`, `bot.confirmed` and
`fallback.clarify`: every rule above it targets a state `CONFIRMING` can
legally reach and every rule below targets one it cannot, so moving it down
makes a bot answering a read-back with "yes, that is correct" drive
`confirming -> confirming` and kill the conversation. That shipped broken once.

**The transition table is the authority, and it is swept.**
`test_caller_rules.py` drives every non-terminal state against every shape of
reply and asserts the resulting transition is legal. If you add a rule or a
state, that test is what tells you whether the table still agrees — do not
weaken it. `ALLOWED[INTRODUCING]` omitting `CONFIRMING` was a real defect: a
bot that answered the objective in its first reply had the read-back rejected.

**The caller never sees `expected_outcomes`.** `CallerContext` has no such
field, deliberately, so the caller cannot recite what it is marked against.
Outcome matching happens in the orchestrator's `report()`, and
`outcomes_observed` is a keyword indicator, not a score — its own API
description says so, because evaluation is Phase 11.

**Validation runs before synthesis, always.** `CallerService.validate`
rejects an empty or overlong utterance, an illegal transition, nine
instruction-leak patterns, and any identifier-shaped digit run not traceable
to a known fact. The rule engine structurally cannot fail most of these; they
exist for the model provider that replaces it, which is why they live in the
service and not in the provider. A provider cannot be trusted to police
itself. The identifier threshold is five digits, not four, so a caller can say
"I registered in 2019" — do not lower it without reading the comment.

**A transcription failure is a null turn; a bad upload is a 4xx.** Three
outcomes that look alike and must not be merged: the bot said nothing (empty
transcript, a bot defect), we could not transcribe it (`content=None` plus a
`transcription_error`, our problem, conversation continues), and the request
was malformed (re-raised, nothing persisted, so a `.txt` upload does not get
`200 OK` and a null turn indistinguishable from silence). The split lives in
`_REQUEST_DEFECTS` in the orchestrator.

**Redact provider error text.** Both the transcription and synthesis failure
paths put a string into `turn_metadata`, which is also returned on the API
surface. Pass it through `redact` — these two sites shipped unredacted once,
the same class of defect Phase 4 fixed twice.

### The language-model caller

Full design in `docs/CALLER.md`. Five rules that are easy to break:

**Live calls are not authorised, and a setting cannot authorise them.**
`LIVE_CALLS_AUTHORISED` in `app/caller/llm/budget.py` is a constant and is
`False`. Do not flip it, do not add a setting that bypasses it, and do not
write a live Sarvam test, without the owner's explicit instruction to begin
live testing. The ₹100 ceiling is a maximum for that later work, not
permission. No request has ever been sent to Sarvam; do not write that one has.

**Unknown is never zero.** A missing price refuses the request; missing token
usage, a timeout and a failed request are charged at the worst case; an
unreadable ledger refuses. `usage`, `model_reported` and `seed_honoured` stay
`None` when the provider did not establish them.

**`uses_language_model` is derived from turn evidence**, never from the
configured provider. A Sarvam-configured run whose turns all fell back is
`false`. A fallback turn is never recorded as generated.

**The fallback is the rule engine and only the rule engine.** No list of
alternative models, so a failing provider can never trigger a request to
another paid one. The client sends once; retrying belongs to the strategy,
where the attempt limit and the budget can see it.

**The prompt is built from `CallerContext` alone.** Do not pass a scenario,
a database row or settings into `build_messages`: the signature is the
information boundary that keeps `expected_outcomes` away from a model.

The two Sarvam models are separate entries in `sarvam_contract.MODELS` and
are not assumed alike: `reasoning_effort` is sent explicitly to `sarvam-105b`
and never to `sarvam-105b-conversations`.

### The pipeline

Full design in `docs/PIPELINE.md`. Six rules that are easy to break:

**The execution mode is the honesty control.** `OFFLINE_SIMULATION` moves no
audio, `AUDIO_FIXTURE_TEST` runs every stage with the bot stubbed, only
`EXTERNAL_BOT_TEST` may be described as testing a voice bot, and
`TEXT_BOT_TEST` tests what an external bot says over HTTP and nothing about
audio. `RunEngine._check_adapter_fits_mode` refuses an adapter whose exchange
the mode cannot describe; keep `bot_text_externally_received` counted from
the replies, like its audio twin. `TELEPHONY_TEST` exists
in the enum and is excluded from `IMPLEMENTED_MODES`, so a run cannot be
created in it — an enum member that cannot be used is the honest record of the
gap. Do not add it to that set until telephony genuinely exists.

**`bot_audio_externally_received` must stay computed from the replies, not from
the mode.** A single fixture reply clears it permanently, which is what makes a
mislabelled `external_bot_test` visible. Deriving it from the requested mode
would turn it into a restatement of the label it exists to check.

**The engine wraps Phase 6; it does not reimplement it.** `next_caller_turn`
decides and synthesises, `submit_bot_audio` transcribes and persists. The
engine owns the degradation, the adapter exchange and the audio validation
between them. Two conversation engines would disagree eventually.

**The original artefact always survives.** `degrade()` returns new bytes and
writes nothing, and a processed artefact records `derived_from`. A degraded file
whose source is gone is not evidence. The variant suffix is a whitelist, like
every other path component — no caller-supplied string reaches a filename.

**A seed is required for anything stochastic**, enforced in
`DegradationConfig.validate`. Noise is scaled from the signal's own RMS so the
stated SNR holds for that utterance, and the achieved ratio is asserted to
better than 0.5 dB rather than trusted. Nothing here claims simulated noise is
a field recording.

**The concurrency limiter is process-wide, and must stay that way.**
`slots_for_limit` is `lru_cache`d on the limit so every request shares one
instance; a per-request limiter counts to one and enforces nothing, which is
how `PIPELINE_MAX_CONCURRENT_RUNS` spent a whole phase unused. It refuses with
503 rather than queueing, it releases in a `finally` so cancellation and
timeouts cannot leak a slot, and `_admitted` is re-entrant because
`supply_bot_audio` calls `run_to_completion` and would otherwise 503 against
its own slot. Do not swap it for an `asyncio.Semaphore`: a waiting semaphore
binds its waiters to one event loop, and this one is shared across the loops
that `asyncio.run` creates.

**Three failures that must not be merged:** the bot said nothing (empty
transcript, a bot defect), we could not transcribe it (`content=None` plus a
`transcription_error`, our problem, the run continues), and the audio was not
decodable (the run fails `audio_validation_failed`). On the manual endpoint a
malformed *upload* is refused with a 4xx and leaves the run waiting, so the
operator can retry — a mistyped filename is not a reason to discard a
conversation.

### Bot tests ("Test my bot")

The plan and what comes next: `docs/ONE_CLICK_TEST_PLAN.md`. Ten rules:

**A written test's answer key never comes from the AI** (`docs/GENERATED_TESTS.md`).
`generation/planner.py` picks what to test and what is right from the profile
the owner saved; the AI only words the situation. `evaluation/checks.py` then
judges by rules first, and an AI failure needs a reply of the bot as proof.
Never tune on a `held_out` set in `benchmarks/checks/`; a changed prompt raises
`PROMPT_VERSION` and is measured again. A `look` result never decides anything:
its measured precision was 0.67.

**A test is ordinary runs.** `pipeline/bot_test_runner.py` drives the same run
engine and evaluator as any other run; do not add a second scoring path.
`evaluation/findings.py` only groups what the evaluator established.

**A `custom` bot is described, never guessed at run time.** `bots/detect.py`
finds its `message_format` once, while connecting, from what the bot itself
answers, and the form asks when a part is not plain. A run follows the saved
format exactly.
A message is resent only if the connection never opened: the bot does not know
our idempotency key.

**Our failure is "not judged", never "failed".** A crash, a restart or a full
server costs a conversation its verdict, not the bot its score.

**A voice bot is tested with the `local` tools or not at all**.
Hindi is an optional extra with its own listener: Whisper small misheard Hindi
clock times, so a wrong booking could have passed. Do not change a listener or
add a language without repeating the measurement in `docs/VOICE.md`. Keep Piper
(GPL) and the `rohan` voice (no redistribution) out of the repository and images.

**An AI opinion is never a result.** (The checks of a written test are; an
"Ask the AI" opinion is not.) `opinion_service` stores it beside the
run, not in its evaluations, and nothing may count it, colour it as pass or
fail, or drop the words that say it is unproven. The model must stay on this
machine: `problem_with` in `clients/ollama.py` is what makes it free.

**A fact's answer never reaches the caller.** The owner's `facts` become
`fact-question` scenarios; the caller asks and leaves, and the evaluator alone
compares the reply (`expected_answer`, `app/caller/answers.py`).

**The owner's booking list is looked at, never kept.** `booking_check` reads it
around each booking conversation and stores only the result. It can hold real
customers' details: do not store, log or return any of it. A list we cannot
read is "not judged".

**Edit a pack, raise its `version`.** Results are compared only within one
version, and each version has its own suite, so old scores keep their scenario.

**The runner sleeps before its first database call**, so a server that cannot
reach PostgreSQL still starts and stops at once.

### The frontend (Phase 13)

Its pages are listed in `docs/FRONTEND.md`. Six rules that are easy to break:

**`lib/api/client.ts` is the only module that calls the API**, and the browser
calls only its own origin (`/api/v1` is rewritten to `BACKEND_URL`), so the
HttpOnly session cookie is first-party. Never return the token to script. There
is no mock mode and no fallback data: a failed call renders an error, because
plausible data while the backend is down makes a broken deployment look fine.

**`lib/api/types.ts` is transcribed, not invented.** A misspelled query
parameter is *ignored* by FastAPI, not rejected.

**"Not judged" and "failed" stay two things**, in words, colour and counts.

**Blue means action, selection or focus, never a result.** A result colour
always comes with a word.

**The example result on `/` is real**, copied from the practice bot and
labelled as it. `test_bot_tests.py` asserts it; change both together.

**`cacheComponents` is on, so `export const dynamic` is forbidden.** Data access
goes behind `<Suspense>`. Every page renders per request (`instant = false` and
`await connection()` in the root layout) because the CSP nonce cannot exist in a
prerendered shell; do not remove either line, and do not add `'unsafe-inline'`
to `script-src`. `min-w-0` on grid and flex children is load-bearing.

### Authentication and tenancy (Phase 14)

Full design in `docs/AUTH.md`. Six rules that are easy to break:

**Every private route declares its check; the sweep enforces it.**
`tests/test_access_control.py` walks the OpenAPI document: every operation
outside `PUBLIC` must answer 401 with no credential, and every route with a
path id must answer 404 to an outsider and 403 to a viewer on a write. A new
route that forgets `dependencies=[RunAccess.VIEW]` (or the like, from
`app/api/access.py`) fails that test. Do not add to `PUBLIC` casually.

**A foreign resource is a 404, never a 403.** `access_service` raises the
same `NotFoundError`, with the same resource name, for "does not exist" and
"exists in a workspace you are not in". A 403 there confirms the id is real.
403 is for a member whose role is too low.

**A run's scenario must be its suite's own.** `require_run_target` checks
both, because a member could otherwise open a run in their own suite against
another tenant's scenario id and read it back through the report.

**Listings are scoped by `visible_project_ids`; `None` means unscoped and
only the CLI passes it.** Every repository listing takes `project_ids`. The
CLI holds database credentials and is a different trust boundary.

**Credentials never echo.** Passwords are `SecretStr`; the 422 handler drops
the input of any `password`/`token`/`secret` field; only a token's SHA-256 is
stored. Every login failure is one 401 with one message, and an unknown
email still pays for a full scrypt verification.

**Tests run as the default tenant unless they say otherwise.**
`api_client` is signed in as the owner of a per-test workspace, and a suite
flushed without a project goes to its `Default` project (a `before_flush`
hook in `conftest.py`). Tests about authentication use `anonymous` and
`tests/auth_helpers.py`. The no-database `client` fixtures override
`get_principal` - a test seam only; nothing in the app bypasses it.

### Front ends share services, not messages

The API and the CLI both call `services/`. A domain error that suggests a
remedy must not name one front end's mechanism: `delete_suite` takes a
`cascade_remedy` phrase so the HTTP refusal says `cascade=true` and the CLI
says `--cascade`. Telling a shell user to pass `cascade=true` sends them
looking for a flag that does not exist.

The CLI translates domain errors in `DomainErrorGroup.invoke`, inside the
Typer app — not in `main()`. Doing it in `main()` meant only the console script
got messages and exit codes; every other entry point got a bare `1`.

`app/cli/__init__.py` exports only `app`. Binding the entry function as `main`
there would shadow the `app.cli.main` submodule, so `app.cli.main` would
resolve to a function and patching the module by path would fail.

### Counting the API surface

**Never count endpoints by walking `app.routes`.** The installed FastAPI
mounts included routers lazily as internal `_IncludedRouter` objects instead
of flattening them onto the application, so the walk yields 7 entries — the
four docs routes plus `/` and `/health` — and reads as "the v1 API is not
mounted". It is mounted.

The generated OpenAPI document is the authority, and `scripts/api_surface.py`
is the single place the documented figures come from:

```bash
python scripts/api_surface.py          # 87 paths, 112 operations
python scripts/api_surface.py --json   # machine-readable
```

It counts operations by subtracting the Path Item Object's fixed
non-operation fields (`$ref`, `summary`, `description`, `servers`,
`parameters`) rather than matching a method allow-list, and it reports any key
it cannot classify instead of silently miscounting. One WebSocket route
(`/api/v1/transcription/stream`) is deliberately absent from the schema —
OpenAPI 3.1 cannot describe a WebSocket — so it is counted separately in prose,
never folded into the operation count.

If the numbers change, run the script and update `docs/API.md` and this file
together. Do not hardcode a figure the script does not produce.

### Database

- **Alembic owns the schema.** The application must never call
  `Base.metadata.create_all()`. Every change is a migration.
- Add new models to `app/models/__init__.py`, or Alembic autogenerate will
  silently miss them.
- Run `alembic check` after changing a model — it fails when models and
  migrations have drifted.
- UUID primary keys, `timestamptz` timestamps, explicit `ondelete` on every
  foreign key.
- `Enum(...)` needs `create_constraint=True`. SQLAlchemy defaults it to
  `False`, which leaves the column an unvalidated VARCHAR enforced only in
  Python.

### Sessions are synchronous

Handlers that touch the database are `def`, not `async def`, so FastAPI runs
them in a worker thread. Do not introduce an async engine without changing
this decision deliberately — see `app/db/session.py` for the reasoning.

### YAML

Parse with `yaml.safe_load` only. `yaml.load` can construct arbitrary Python
objects and turns a scenario file into remote code execution. Size, node-count
and depth limits in `app/services/scenario_loader.py` exist to stop
anchor/alias expansion bombs; do not remove them.

`safe_load` still builds *cyclic* objects from a recursive alias, so
`_measure` tracks object identity along its active recursion path and raises
`ScenarioRecursionError`. Two things to preserve if you touch it: the set is an
**active path**, not a seen-ever set (a seen-ever set would wrongly reject the
second reference to a shared anchor), and ids are discarded in a `finally` so a
deeper exception cannot leave a stale entry behind. Do not rely on
`MAX_YAML_DEPTH` to catch cycles — that only worked because it happened to be
below Python's recursion limit.

## Testing

```bash
pytest                                  # 3649 collected; 3608 pass, 41 live ones skipped (Windows also skips 1 symlink test)
pytest backend/tests/test_database.py   # one module
ruff check . && ruff format --check .   # from the repository root
npm --prefix frontend test              # frontend unit tests (node --test)
npm --prefix frontend run test:components  # component tests (vitest, jsdom)
```

- `filterwarnings = ["error"]` is set. A new deprecation warning **fails the
  suite** — fix the cause rather than widening the filter. In particular use
  Starlette's current status constant names (`HTTP_413_CONTENT_TOO_LARGE`,
  `HTTP_422_UNPROCESSABLE_CONTENT`).
- **Ruff's scope is the tracked Python source, and that is deliberate.**
  `include` is set explicitly in `pyproject.toml` **without `*.md`**, because
  Ruff's default includes Markdown and formats the Python blocks inside it —
  which made `ruff format --check .` a gate over prose that could fail with no
  Python touched. `.agents` and `.claude` are excluded as untracked local
  tooling. The invariant: Ruff's scope equals `git ls-files "*.py"` plus
  `pyproject.toml`. Check it with `ruff check . --show-files`, and do not
  re-add `*.md` or drop those excludes without re-reading this.
- **Never quote a formatted-file count you have not just measured.** The
  figure moved three times across phases 7 and 8 because the gate's scope was
  growing silently, not because code was added.
- Database tests need PostgreSQL (`docker compose up -d db`). They create and
  drop their own `bhashabench_test` database and are never allowed to skip
  silently.
- Never write `assert True`. Every behavioural change needs a test that can
  actually fail.
- Do not import the `TestSuite` or `TestRun` ORM classes under their real
  names into a test module — pytest tries to collect any module-level
  `Test*` class. Alias them (`TestSuite as SuiteModel`).
- A class-scoped fixture must not be written as an instance method; pytest 9
  deprecates it, and `filterwarnings = ["error"]` turns that into an error.
  Use a module-level fixture.
- CLI tests drive the real Typer app through `CliRunner`, with
  `app.cli.main.session_scope` rebound to the test's rolled-back transaction.
  Do not test CLI behaviour by calling the command functions directly — that
  skips the argument parsing and the exit codes, which is most of what a CLI
  is.

## Local environment notes

- `DATABASE_URL`'s port **must match `POSTGRES_HOST_PORT`**. They can
  disagree, and host-side tooling — including `alembic upgrade head` — will
  then connect to whatever else is on the old port.
- `alembic.ini` lives in `backend/`, not the repository root, so it is present
  inside the Docker image. Run Alembic from `backend/`.
- The repository sits inside a OneDrive-synced folder on the primary
  development machine, which makes `pip install` and `npm install` slow.
- `uvicorn` is installed without the `[standard]` extra deliberately; those
  extras compile from source on new CPython releases.

## Git

- **A larger change gets a `feature/<name>` branch** (owner, 2026-12-31) and is
  merged into `main` only with the owner's approval. CI runs on both. There is
  no `develop` branch.
- **Commit each independently completed and tested unit, then push it.**
  A unit is one coherent piece of engineering whose tests pass. Push it to
  its branch when it is done; do not hold finished work until the end
  of a phase. This is a standing approval from the owner and replaces the
  earlier push-only-on-approval rule.
- **Never push unverified or failing work.** Before a push the relevant
  tests pass, Ruff is clean and the diff has been read. Passing locally is
  not the same as passing in a clean checkout: the first CI run failed on
  generated files that existed only on the development machine.
- **After every push, verify.** Confirm `git rev-parse HEAD` equals
  the remote branch, then check the GitHub Actions run for that
  commit. Do not report CI as passing until it has finished and passed; a
  red run is reported and fixed before more work is stacked on it.
- **Never create a commit to inflate activity.** No splitting one change
  into several, no empty or cosmetic commits. The history should show
  real progress and nothing else.
- **Stage explicit paths**, never `git add .` or `git add -A`. Local agent
  tooling (`.agents/`, `.claude/`, `skills-lock.json`) is excluded through
  `.git/info/exclude` and must never be committed.
- One concern per commit. Never bundle unrelated changes; split a file
  that mixes concerns rather than committing it whole.
- Conventional Commits. Explain **why** in the body, not just what.
- Never force-push or rewrite pushed history.
- The owner's standing authorisation (see Phase discipline) covers
  starting the next phase and adding migrations a phase needs. It never
  covers a paid provider call or any spending.
- Roll back with `git revert`, never with `reset` on pushed history.
- Review `git diff --cached` before committing: no secrets, no build
  artefacts.

## Documentation to keep in sync

| File | When |
|------|------|
| `README.md` | what a user can do, or the top-level folders, change |
| `docs/README.md` | a document is added, renamed or removed |
| `docs/API.md` | an endpoint changes |
| `docs/DEVELOPMENT.md` | setup, commands or environment variables change |
| `docs/TESTING.md` | a test module or CI step changes |
| `docs/ARCHITECTURE.md` | a structural decision is made or revised |
| `docs/DATABASE.md` | the schema changes |
| `docs/SCENARIO_FORMAT.md` | the scenario specification or bundle format changes |
| `docs/CLI.md` | a command, flag, exit code or output format changes |
| `docs/PROVIDERS.md` | a provider contract, capability, limitation or verification status changes |
| `docs/CALLER.md` | a caller state, rule, validation check, limit, endpoint, LLM control or evidence field changes |
| `docs/PIPELINE.md` | an execution mode, degradation profile, bot adapter, artefact rule or run endpoint changes |
| `docs/EVALUATION.md` | a metric, normalisation step, criterion or the evaluator version changes |
| `docs/AUTH.md` | a credential, session, cookie, role, permission or tenancy rule changes |
| `docs/TELEPHONY.md` | a telephony provider, guardrail, status rule or webhook rule changes |
| `docs/DEPLOYMENT.md` | a deployment target, image, compose service, runbook or priced item changes |
| `docs/STORAGE.md` | a storage backend, key rule, retention or deletion behaviour changes |
| `docs/REPORTING.md` | an aggregate, statistical rule, export format or analytics endpoint changes |
| `docs/SECURITY.md` | a security control, known gap or incident changes |
| `docs/BOT_PROTOCOL.md` | the bot protocol changes |
| `docs/VOICE.md` | the speech tools, their setup, languages or measured accuracy change |
| `docs/GENERATED_TESTS.md` | how written tests are planned, worded or judged changes, or their accuracy is measured again |
| `docs/ONE_CLICK_TEST_PLAN.md` | a step of the bot-test plan is built or changed |
| `docs/FRONTEND.md` | a route, design token, primitive or API-client rule changes |
| `backend/tests/fixtures/audio/README.md` | an audio fixture is added or changed |
| `scenarios/README.md` | a reference scenario is added or changed |
| `docs/DEVELOPMENT_ROADMAP.md` | a phase's scope or status changes |
| `.env.example` | any configuration variable is added or renamed |
| the path/operation counts in `docs/API.md` and this file | an endpoint is added or removed — rerun `python scripts/api_surface.py`, never hand-count |
| the test counts in `README.md`, `docs/TESTING.md` and this file | tests are added or removed — rerun `pytest --collect-only -q`, and keep the per-module table summing to the collected total |
| `CLAUDE.md` | these instructions change |

After editing anything in `scenarios/`, regenerate
`scenarios/bundles/indian_language_reference.yaml` (the command is in
`scenarios/README.md`). A test fails if the bundle is stale.

The phase-status tables in `CLAUDE.md` and the roadmap must
agree — they are the first thing a reader checks to learn what actually works.
