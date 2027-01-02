# API reference

The API exposes **87 paths and 112 HTTP operations**, plus one WebSocket route
that OpenAPI 3.1 cannot describe (`/api/v1/transcription/stream`), which is
counted separately.

Those figures come from the generated OpenAPI document, never from a hand
count and never from walking `app.routes` — the installed FastAPI mounts
included routers lazily, so that walk sees only the routes declared directly
on `app` and wrongly reads as "the v1 API is not mounted". Recompute them with:

```bash
python scripts/api_surface.py          # paths, operations and the full table
python scripts/api_surface.py --json   # same, machine-readable
```

## Meta and health

| Method | Path | Returns |
|--------|------|---------|
| `GET` | `/` | Product name, tagline, version, environment, docs path |
| `GET` | `/health` | `{"status": "ok", "version": "0.1.0"}` — cheap liveness probe |
| `GET` | `/api/v1/health` | Per-subsystem health, uptime and a UTC timestamp |
| `GET` | `/api/v1/languages` | The 13 supported languages with endonym, script and locale |

## Authentication

See [docs/architecture/AUTH.md](../architecture/AUTH.md).

| Method | Path | Returns |
|--------|------|---------|
| `GET` | `/api/v1/auth/options` | Public. `{"signup_enabled": bool, "email_enabled": bool}` |
| `POST` | `/api/v1/auth/signup` | 201 with the new user and their own workspace. 403 unless `AUTH_ALLOW_SIGNUP=true` |
| `POST` | `/api/v1/auth/login` | Signs in. `session_type=cookie` (default) sets an HttpOnly, SameSite=Strict cookie and returns no token; `bearer` returns the token once. Every failure is the same 401 |
| `POST` | `/api/v1/auth/logout` | 204; revokes the session and clears the cookie |
| `GET` | `/api/v1/auth/me` | The signed-in user, their workspaces and roles, and the session's expiry |
| `POST` | `/api/v1/auth/password` | Changes the password and revokes every other session |
| `POST` | `/api/v1/auth/password/forgot` | Public. 202 whether or not the address has an account; emails a one-hour link. 409 where the site sends no email, 429 after three emails an hour to one address |
| `POST` | `/api/v1/auth/password/reset` | Public. 204; `{token, password}` from the link. Works once, signs every session out; 422 for a spent or expired link |
| `POST` | `/api/v1/auth/email/send` | 202; emails the confirmation link again |
| `POST` | `/api/v1/auth/email/confirm` | Public. 204; `{token}` from the link |
| `POST` | `/api/v1/auth/delete-account` | 204; `{password}`. Deletes the account and every workspace only it belongs to. 409 while a test runs, or as the only owner of a shared workspace |

## Workspaces, members and projects

A workspace the caller is not a member of answers 404. Roles and rules: [docs/architecture/AUTH.md](../architecture/AUTH.md).

| Method | Path | Returns |
|--------|------|---------|
| `GET` / `POST` | `/api/v1/workspaces` | The caller's workspaces with their role / create one (caller becomes owner; a `Default` project is created) |
| `GET` | `/api/v1/workspaces/{id}` | One workspace |
| `GET` / `POST` | `/api/v1/workspaces/{id}/members` | Members and roles / add an existing account by email (admin or owner) |
| `PATCH` / `DELETE` | `/api/v1/workspaces/{id}/members/{user_id}` | Change a role / remove a member or leave. The last owner is kept (409) |
| `GET` / `POST` | `/api/v1/workspaces/{id}/projects` | Projects / create one (admin or owner) |
| `GET` / `PATCH` / `DELETE` | `/api/v1/projects/{id}` | One project / rename or describe it / delete it while empty (admin or owner) |

## Connected bots (bring your own bot)

A workspace connects a chatbot it already runs, over one of the two published
protocols ([docs/guides/BOT_PROTOCOL.md](BOT_PROTOCOL.md)); the guide is
[docs/guides/CONNECT_YOUR_BOT.md](CONNECT_YOUR_BOT.md). The token is stored
AES-GCM-encrypted and never returned. Saving contacts nothing; only a
successful check makes an integration `connected`, and only a connected one
can be named by a run (`bot_integration_id`).

| Method | Path | Returns |
|--------|------|---------|
| `GET` / `POST` | `/api/v1/projects/{id}/bot-integrations` | The project's connected bots / save one (`unverified`; member or above) |
| `POST` | `/api/v1/projects/{id}/bot-integrations/detect` | `{url, token?}`. Sends the bot at most ten short messages to work out its message format, and saves nothing. `connected` comes with the `example` it accepted, its `reply` and how it takes its key; any other outcome of a check, or `unknown_format`, comes with a `message` saying why |
| `GET` / `PATCH` / `DELETE` | `/api/v1/bot-integrations/{id}` | One / change it (a new URL, token or `message_format` resets it to `unverified`; `facts` replaces the list of up to five `{question, answer}` every test also asks; `bookings_url` and its optional `bookings_token` name the owner's booking list, read around each booking conversation, an empty value removes it, and only the key's hint is returned) / remove it (admin or owner) |
| `POST` | `/api/v1/bot-integrations/{id}/check` | Contacts the bot through the run's own adapter and records the outcome: `connected`, `authentication_failed`, `target_refused`, `host_not_found`, `not_a_bot` (the link opens a web page, or nothing), `unreachable`, `timeout`, `protocol_error` or `session_rejected`, with each capability verified, failed or not exercised |

## Bot tests ("Test my bot")

A test runs every conversation of a pack in the background and turns the
results into findings. It survives a server restart; a conversation cut off by
one is reported as not judged.

| Method | Path | Returns |
|--------|------|---------|
| `GET` | `/api/v1/test-packs` | The packs, their languages and situations |
| `POST` | `/api/v1/bot-integrations/{id}/tests` | 202. Checks the connection, then starts the test: `{"pack": "appointment", "languages": ["en-IN", "hi-IN"]}`. 409 with the reason when the bot cannot be reached or is already being tested; 422 for a language the pack lacks, or a voice bot when Hindi is asked for or the speech tools are off (`VOICE.md`) |
| | the same, for tests written for the bot | `{"plan_id": "..."}`. To repeat an earlier test on the same conversations: `{"retest_of": "...", "only_not_passed": true}`. A voice bot also takes `condition`: `clean`, `phone_line`, `noisy_line`, `fast_speech` or `slow_speech` |
| `GET` | `/api/v1/projects/{id}/bot-tests` | The project's tests, newest first (`integration_id`, `latest=true` for one per bot) |
| `GET` | `/api/v1/bot-tests/{id}` | Progress, findings, each conversation's result, whether it was spoken (`voice`), reply times, and what changed since the previous test |
| `POST` | `/api/v1/bot-tests/{id}/cancel` | Stops the test; finished conversations keep their results |

## Tests written for one bot

How they are made and how often they are right:
[GENERATED_TESTS.md](../evaluation/GENERATED_TESTS.md). Each `POST` that asks the AI for
something answers 202 and works in the background; ask again with `GET`. All
are 409 with the reason when no AI is configured.

| Method | Path | Returns |
|--------|------|---------|
| `POST` / `GET` | `/api/v1/bot-integrations/{id}/profile-draft` | Have a description turned into a proposed profile / the proposal, with what was left out because the description does not say it. Save the corrected one as `profile` with `PATCH` on the bot |
| `POST` / `GET` | `/api/v1/bot-integrations/{id}/test-plans` | Have up to 50 tests written, `{"count": 10}` / the bot's sets, newest first |
| `GET` / `DELETE` | `/api/v1/test-plans/{id}` | One set / delete it; results of tests that ran are kept |
| `PATCH` / `DELETE` | `/api/v1/test-plans/{id}/tests/{key}` | Change one test / remove it |
| `POST` | `/api/v1/test-plans/{id}/tests/{key}/rewrite` | Have one test worded again |
| `POST` | `/api/v1/bot-tests/{id}/follow-ups` | Have a few more tests written around one that did not pass |

## Telephony (mocked provider only)

No route places a call: no run mode can use one. See [docs/architecture/TELEPHONY.md](../architecture/TELEPHONY.md).

| Method | Path | Returns |
|--------|------|---------|
| `POST` | `/api/v1/telephony/events/{provider}` | A signed call-status event from the configured provider (no session; the signature is the credential). 401 unsigned or tampered, 404 unknown provider or call, `applied: false` for duplicates and stale events |
| `GET` | `/api/v1/test-runs/{id}/telephony/calls` | A run's calls with provider, `mocked`, masked number, status and every event as received |

## Test suites

Every route below needs a session; a suite in a workspace you are not in is
404. Roles and the full enforcement table: [docs/architecture/AUTH.md](../architecture/AUTH.md).

| Method | Path | Returns |
|--------|------|---------|
| `POST` | `/api/v1/suites` | 201 with the created suite in `project_id` (inferred only when you can edit exactly one project). 409 if the name is taken in that project |
| `GET` | `/api/v1/suites` | Paginated list of the suites you can see, newest first (`limit`, `offset`, `project_id`) |
| `GET` | `/api/v1/suites/{suite_id}` | One suite with its scenario count. 404 if unknown |
| `PATCH` | `/api/v1/suites/{suite_id}` | Updates the name, the description, or both. 409 on a duplicate name |
| `DELETE` | `/api/v1/suites/{suite_id}` | 409 if the suite still holds scenarios. `?cascade=true` deletes them with it |

## Scenarios

| Method | Path | Returns |
|--------|------|---------|
| `POST` | `/api/v1/suites/{suite_id}/scenarios` | 201. Takes `{"yaml": "..."}` |
| `GET` | `/api/v1/suites/{suite_id}/scenarios` | Paginated summaries, ordered by name |
| `GET` | `/api/v1/scenarios/{scenario_id}` | One scenario with its full specification |
| `PUT` | `/api/v1/scenarios/{scenario_id}` | Replaces the definition. Takes `{"yaml": "..."}` |
| `DELETE` | `/api/v1/scenarios/{scenario_id}` | 204; 409 when recorded runs use it (archive it instead) |
| `POST` | `/api/v1/scenarios/{scenario_id}/archive` | Hide from listings and new runs; its runs stay readable. Idempotent |
| `POST` | `/api/v1/scenarios/{scenario_id}/restore` | Undo archival. Idempotent |
| `POST` | `/api/v1/scenarios/validate` | Validates YAML without storing anything |
| `GET` | `/api/v1/scenario-library` | The reference scenarios that ship with BhashaBench, as YAML, for the editor to start from (signed in; read-only) |
| `GET` | `/api/v1/scenarios` | Searches the whole library. `suite_id`, `language`, `name`, repeatable `tag`, `limit`, `offset` |
| `POST` | `/api/v1/scenarios/{scenario_id}/copy` | 201. Copies into another suite with a new id. Takes `{"target_suite_id": ..., "new_name": ...}` |
| `POST` | `/api/v1/scenarios/{scenario_id}/move` | Moves to another suite, keeping the id |
| `POST` | `/api/v1/transcription` | Transcribes one uploaded audio file (`multipart/form-data`). Container identified from content, not from the declared type |
| `GET` | `/api/v1/transcription/providers` | Every registered provider with its capabilities, limitations and documentation gaps - including ones missing a credential |
| `POST` | `/api/v1/speech/generate` | Synthesises text to speech and returns the **binary audio** with its media type. Metadata travels in `X-Speech-*` headers; a measurement header is present only when it could be verified from the audio |
| `GET` | `/api/v1/speech/providers` | Every synthesis provider with its voices, languages, audio formats, speed range and documentation gaps |
| `POST` | `/api/v1/caller/conversations` | 201. Opens a caller conversation for one scenario. Takes `{"suite_id": ..., "scenario_id": ...}` |
| `POST` | `/api/v1/caller/conversations/{id}/turns` | Produces and persists the caller's next utterance |
| `POST` | `/api/v1/caller/conversations/{id}/bot-text` | Records the bot's reply as text, skipping transcription |
| `POST` | `/api/v1/caller/conversations/{id}/bot-audio` | Transcribes the bot's reply and records it. A failure is a turn with `content: null`, never an empty transcript |
| `GET` | `/api/v1/caller/conversations/{id}` | State, outcome, turn counters and the rules that fired |
| `GET` | `/api/v1/caller/conversations/{id}/turns` | Every turn of the conversation, in order |
| `POST` | `/api/v1/caller/conversations/{id}/terminate` | Ends a conversation; outcome `aborted`, which is not a bot defect |
| `GET` | `/api/v1/caller/providers` | Caller providers with their capabilities and limits, plus an `evon_status` field stating that Gnani Evon is not implemented |
| `POST` | `/api/v1/test-runs` | 201. Creates a test run for one scenario and records its execution mode. Executes nothing |
| `GET` | `/api/v1/test-runs` | Paginated run history, newest first. Filters on `suite_id`, `status`, `mode`, `language`, `outcome` and `scenario`. Only runs the pipeline created are listed; a caller-only conversation records no pipeline metadata and stays addressable through `/api/v1/caller` |
| `POST` | `/api/v1/test-runs/{id}/start` | Runs turns until terminal, or until the run needs audio from outside. A run left `running` with `awaiting_bot_audio_for_turn` is waiting, not failed |
| `POST` | `/api/v1/test-runs/{id}/bot-audio` | Supplies the bot's reply as audio; it is validated, transcribed and the run continues |
| `POST` | `/api/v1/test-runs/{id}/bot-text` | Supplies the bot's reply as text for an offline run with the manual adapter; the run continues |
| `POST` | `/api/v1/test-runs/{id}/cancel` | Stops a run. Outcome `cancelled`, never `failed` - an operator's decision is not a finding about the bot |
| `GET` | `/api/v1/test-runs/{id}` | State, counters and outcome |
| `GET` | `/api/v1/test-runs/{id}/turns` | Every utterance of the run's conversation |
| `GET` | `/api/v1/test-runs/{id}/artifacts` | Audio references and measured metadata. A degraded artefact names the original it came from |
| `GET` | `/api/v1/test-runs/{id}/artifacts/{turn_index}/audio` | The stored audio for one turn (`?variant=original\|processed`), with single-range `bytes=` support so a player can seek. Needs the viewer role in the run's workspace, or a signed link from `POST .../audio-links` |
| `POST` | `/api/v1/test-runs/{id}/audio-links` | A signed link, valid at most 15 minutes, that opens one turn's audio (or the recording) without a session. Bound to that file and to its minter, whose access is re-checked on every use. See [docs/architecture/STORAGE.md](../architecture/STORAGE.md) |
| `DELETE` | `/api/v1/test-runs/{id}` | Deletes a finished run, its evidence and every stored audio file (admin or owner). 409 while in flight or for a protected historical run. Not reversible |
| `GET` | `/api/v1/test-runs/{id}/recording` | The full-conversation recording's manifest: status, duration, and each segment linked to its turn artefact. Assembled after the run, no silence inserted. See [docs/architecture/STORAGE.md](../architecture/STORAGE.md) |
| `GET` | `/api/v1/test-runs/{id}/recording/audio` | The recording itself, 16-bit mono WAV, with `Range` support. Same access rules as turn audio |
| `GET` | `/api/v1/test-runs/{id}/report` | Full evidence: state, artefacts, caller state transitions and every stage with its measured duration. Measurements, not scores |
| `GET` | `/api/v1/test-runs/bot-adapters/available` | Bot adapters with their capabilities and whether each is configured, plus the execution modes a run may use |
| `POST` | `/api/v1/test-runs/{id}/evaluations` | Evaluates the run from its stored evidence and appends the result: a `pass` / `fail` / `undetermined` verdict with per-criterion reasons, and every metric with its working. See [docs/evaluation/EVALUATION.md](../evaluation/EVALUATION.md) |
| `GET` | `/api/v1/test-runs/{id}/evaluations` | Every evaluation of the run, newest first |
| `GET` / `POST` | `/api/v1/test-runs/{id}/opinion` | What a local AI model thinks of a finished conversation: `off`, `none`, `reading`, `done` or `failed` / ask it (202, member or above). Never part of a result |
| `POST` | `/api/v1/test-runs/{id}/turns/{turn_index}/reference` | Records a reviewed reference transcript for a bot turn - the ground truth WER and CER need. Append-only; 409 for a caller turn |
| `GET` | `/api/v1/test-runs/{id}/turns/{turn_index}/reference` | A bot turn's references, oldest first; the last is used |
| `GET` | `/api/v1/evaluation/metrics` | Every metric's definition, formula, evidence, direction, missing-data rule and limitations. `composite_score` is always null |
| `POST` | `/api/v1/evaluation/error-rate` | WER and CER of a hypothesis against a reference, with the full breakdown. Stores nothing |
| `GET` | `/api/v1/analytics/summary` | Verdict counts and pass rate (pass / (pass + fail), Wilson 95% interval), pooled WER and per-run latency distribution, optionally `group_by` language, scenario, adapter, mode, outcome or suite. See [docs/architecture/REPORTING.md](../architecture/REPORTING.md) |
| `GET` | `/api/v1/analytics/compare` | Two evaluated runs side by side with per-metric deltas and comparability warnings. 409 if either is unevaluated; makes no statistical claim |
| `GET` | `/api/v1/analytics/regressions` | Pass-rate regression between `baseline_*` and `candidate_*` groups by Fisher's exact test; `insufficient_evidence` below five decided runs a side |
| `GET` | `/api/v1/analytics/trend` | Verdict counts and pass rate per day or week |
| `GET` | `/api/v1/analytics/runs.csv` | Runs with their latest verdict and key metrics as CSV, cells neutralised against formula injection |
| `GET` | `/api/v1/test-runs/{id}/export` | One run's metadata, turns, references and latest evaluation as JSON (default) or per-turn CSV |
| `WS` | `/api/v1/transcription/stream` | Streaming transcription. Send PCM frames, receive `started` / `final_transcript` / `completed` events. Not in the OpenAPI document - OpenAPI 3.1 cannot describe a WebSocket; see [docs/architecture/PROVIDERS.md](../architecture/PROVIDERS.md) |
| `POST` | `/api/v1/suites/{suite_id}/scenarios/import` | Bulk import from a bundle. Takes `{"yaml": ..., "dry_run": ..., "atomic": ...}` |
| `GET` | `/api/v1/suites/{suite_id}/scenarios/export` | The suite as a deterministic, re-importable bundle |

Scenario names are unique **per suite**, so two suites may each hold an
`appointment_booking`. See
[`docs/guides/SCENARIO_FORMAT.md`](SCENARIO_FORMAT.md) for the YAML format.

`POST /api/v1/scenarios/validate` returns **200 even for invalid YAML**, with
the verdict in `valid` and field-addressed errors. A 4xx there would make
"your YAML is wrong" indistinguishable from "the validation endpoint is
broken". An oversized body is the exception and returns 413.

## Health output

`GET /api/v1/health` probes the database with `SELECT 1` and reports what it
finds. The `database` component is `ok` when reachable and `unavailable` when
not — `unavailable` rather than `degraded`, because without the database every
suite and scenario endpoint fails. The aggregate follows the worst component.

```json
{
  "status": "ok",
  "service": "BhashaBench",
  "version": "0.1.0",
  "api_version": "v1",
  "environment": "development",
  "timestamp": "2026-11-01T17:40:11.204881Z",
  "uptime_seconds": 1.412,
  "components": [
    { "name": "api", "status": "ok", "detail": "FastAPI application is serving requests." },
    { "name": "configuration", "status": "ok", "detail": "Settings loaded for environment 'development'; .env file present, DATABASE_URL configured." },
    { "name": "database", "status": "ok", "detail": "Connected; SELECT 1 succeeded." }
  ]
}
```

## Errors

Every error, including unhandled exceptions, uses one envelope:

```json
{ "error": { "type": "not_found", "message": "suite '...' does not exist", "status_code": 404 } }
```

| Status | `type` | When |
|--------|--------|------|
| 404 | `not_found` | Unknown suite or scenario id |
| 409 | `conflict` | Duplicate suite name, or duplicate scenario name in a suite |
| 413 | `payload_too_large` | YAML beyond the size limit |
| 422 | `validation_error` | Malformed request body, a non-UUID path segment, or an unsupported `?language=` filter |
| 422 | `yaml_syntax_error` | YAML that will not parse, or an unsafe tag |
| 422 | `scenario_validation_error` | Parsed, but violates the scenario schema |
| 500 | `internal_error` | Unhandled exception; details are logged, never returned |
