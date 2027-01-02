# Database Architecture

PostgreSQL 16, accessed through SQLAlchemy 2.x typed declarative ORM, with the
schema owned entirely by Alembic.

> **Scope.** Phase 2 creates all five tables, and they are still the only five
> — Phase 6 added no table and no migration. `test_suites` and `scenarios` are
> written by the scenario API.
>
> `test_runs`, `call_sessions` and `conversation_turns` were foundational
> schema until Phase 6, which is the first thing to write rows into them: a
> caller conversation is a `call_session` inside a `test_run`, and each
> utterance is a `conversation_turn`. The caller's own evolving state lives in
> the existing JSONB columns under a `caller` namespace —
> `call_metadata.caller` for conversation state, `turn_metadata` for the
> decision and the audio reference — so Phase 8's telephony metadata can share
> the column without collision, and no migration is needed each time the
> caller records something new. See [CALLER.md](CALLER.md).
>
> A conversation opens as `in_progress`, never `pending`: nothing is dialled,
> so there is no pending period, and `dialing`, `no_answer` and `busy` are
> telephony states an offline simulation must not claim.
>
> Two traps worth knowing before writing to those JSONB columns. SQLAlchemy
> does not track mutation *inside* a JSON value, so an in-place edit is
> silently dropped at flush — reassign the whole dict. And the relationships
> are `lazy="raise_on_sql"`, so a collection must be eagerly loaded
> (`selectinload`) rather than touched lazily.

---

## Entity relationships

```mermaid
erDiagram
    TEST_SUITES ||--o{ SCENARIOS : "contains"
    TEST_SUITES ||--o{ TEST_RUNS : "is executed by"
    TEST_RUNS ||--o{ CALL_SESSIONS : "places"
    SCENARIOS ||--o{ CALL_SESSIONS : "is exercised by"
    CALL_SESSIONS ||--o{ CONVERSATION_TURNS : "records"

    TEST_SUITES {
        uuid id PK
        varchar name UK "unique, indexed"
        text description "nullable"
        timestamptz created_at
        timestamptz updated_at
    }

    SCENARIOS {
        uuid id PK
        uuid suite_id FK "ON DELETE CASCADE"
        varchar name "unique per suite"
        text description "nullable"
        varchar language "BCP 47, indexed"
        jsonb spec "validated ScenarioSpec"
        integer spec_version
        timestamptz archived_at "nullable: hidden, runs kept"
        timestamptz created_at
        timestamptz updated_at
    }

    TEST_RUNS {
        uuid id PK
        uuid suite_id FK "ON DELETE CASCADE"
        varchar status "CHECK, indexed"
        timestamptz started_at "nullable"
        timestamptz finished_at "nullable"
        text error_message "nullable"
        jsonb run_metadata
        timestamptz created_at
        timestamptz updated_at
    }

    CALL_SESSIONS {
        uuid id PK
        uuid test_run_id FK "ON DELETE CASCADE"
        uuid scenario_id FK "ON DELETE RESTRICT"
        varchar status "CHECK, indexed"
        varchar provider_call_id "nullable, indexed"
        timestamptz started_at "nullable"
        timestamptz ended_at "nullable"
        integer duration_seconds "nullable, CHECK >= 0"
        text error_message "nullable"
        jsonb call_metadata
        timestamptz created_at
        timestamptz updated_at
    }

    CONVERSATION_TURNS {
        uuid id PK
        uuid call_session_id FK "ON DELETE CASCADE"
        integer turn_index "unique per call, CHECK >= 0"
        varchar speaker "CHECK"
        text content "nullable"
        timestamptz spoken_at "nullable"
        jsonb turn_metadata
        timestamptz created_at
        timestamptz updated_at
    }
```

A suite holds many scenarios and is executed by many runs. Each run places one
call per scenario, and each call records an ordered sequence of turns.

---

## Tables

### `test_suites`

Since Phase 14 every suite belongs to a project (`project_id`, `ON DELETE
RESTRICT`), and names are unique within a project rather than globally. It is
the tenancy anchor: scenarios, runs, conversations, turns and evaluations all
reach their workspace through it.

A named collection of scenarios that are run together.


### `scenarios`

One test case. The validated specification is stored as a single JSONB
document in `spec`.

`spec` carries a **GIN index** (`ix_scenarios_spec_gin`) so the library's tag
filter is an index scan rather than a sequential one. See below.

`archived_at` is set when a scenario is archived. A scenario that recorded
runs use cannot be deleted (`call_sessions.scenario_id` is `ON DELETE
RESTRICT`, so their reports stay readable); `DELETE` answers 409 and names
archival as the remedy. An archived scenario is left out of the API's
listings unless `include_archived=true`, and refused for new runs, while
`GET /scenarios/{id}` and every report that references it still work.

### `test_runs`, `call_sessions`, `conversation_turns`

Foundational. See the scope note above.

`conversation_turns.turn_index` is stored explicitly and unique per call
rather than relying on `created_at` ordering — two turns can share a timestamp
at the resolution the database stores, and a transcript rendered in the wrong
order is worse than useless.

### `run_evaluations`, `transcript_references` (Phase 11)

Both **append-only**. `run_evaluations` holds one row per evaluation of a
run: the `evaluator_version`, a CHECK-constrained `verdict` (`pass`, `fail`,
`undetermined`), the SHA-256 `evidence_fingerprint` of what was read, and the
full `results` document. Re-evaluating adds a row; nothing updates one, so a
run's history under every evaluator version survives.

`transcript_references` holds reviewed ground-truth text for a bot turn. A
correction is a new row and the newest wins; the history of what was reviewed
is kept. `length(text) > 0` is enforced by the database.

Both cascade from their parent (`test_runs`, `conversation_turns`), so neither
outlives the evidence it describes. Rows are stamped with `clock_timestamp()`
rather than `now()`, which is fixed per transaction and would make two rows
written together tie on "latest".

### `telephony_calls` (Phase 8)

One row per call attempt, cascading from its conversation (`call_sessions`).
`(provider, provider_call_id)` is unique; `to_number_masked` must contain a
`*` (the full number is never stored); `mocked` is fixed when the call is
placed; `status` is the last provider status that advanced the call, and
`events` keeps every event as received with whether it was applied. A table
rather than JSONB on the conversation because the guardrails count calls in
progress and sum today's minutes across all runs.

### `users`, `auth_sessions`, `workspaces`, `workspace_memberships`, `projects` (Phase 14)

Identity and tenancy. `users.email` is unique and CHECK-constrained to lower
case, so a write that bypassed the service's normalisation fails instead of
creating a second account. `password_hash` is a self-describing scrypt string
(`app/auth/passwords.py`); no password is stored.

`auth_sessions.token_hash` is the SHA-256 of the bearer token, constrained to
64 hex characters, so a copy of the table is not a set of working
credentials. Sessions carry an absolute `expires_at`, a `last_seen_at` for the
idle timeout, and `revoked_at` for logout; they cascade from their user.

### `bot_integrations` (bring your own bot)

A chatbot a workspace connected, cascading from its project. `(project_id,
name)` is unique. `protocol` is CHECK-constrained to `http`, `ws_voice` or
`custom`; `message_format` (JSONB) describes a `custom` bot's own format, and
a second CHECK makes it present for `custom` and absent for the others.
`facts` (JSONB, `[]` by default) holds up to five questions with the answers the
owner expects; each becomes a conversation in every bot test.
`bookings_url` is the owner's own booking list, with an optional key in
`bookings_credential_sealed` and `bookings_credential_hint`, sealed like the
bot's under a separate binding. What the list holds is never stored: a run's
metadata keeps only `booking_check`, the result.
`credential_sealed` is the AES-256-GCM ciphertext of the bearer token
(`app/core/secretbox.py`), with the row's id as associated data so a
ciphertext copied to another row does not decrypt; `credential_hint` holds the
last four characters and is all any response shows, empty for a bot that has
no key. `check_status`
(`unverified`, `connected`, `failed`) is set only by a connection check and
reset to `unverified` by any change of URL, token or format; `last_check` is that
check's outcome and verified capabilities. Runs reference an integration by
id inside their own metadata, not by foreign key, so a deleted integration
leaves the runs' evidence intact.

### `bot_tests` ("Test my bot")

One automatic test: a bot, a pack and version, the languages, and a
CHECK-constrained `status` (`running`, `completed`, `cancelled`). Its
conversations are ordinary `test_runs` with `bot_test_id` set. A partial
unique index allows one running test per integration. The bot's name is copied
in, and `integration_id` becomes null when the bot is removed, so old results
stay readable.

`workspace_memberships` holds one CHECK-constrained `role` (`owner`, `admin`,
`member`, `viewer`) per user per workspace. `projects` reference workspaces
with `ON DELETE RESTRICT`: there is no workspace deletion, and if one is
added it must not cascade into recorded runs.

---

## Schema decisions

### Why the scenario spec is one JSONB column, not five tables

The specification is a nested document — persona, goal, known facts, expected
outcomes, audio settings, constraints — that is always read and written whole,
is never queried field-by-field, and will keep gaining fields as later phases
add capabilities. Normalising it would mean five more tables and a migration
for every new scenario option, with no query benefit.

It is **not** an unvalidated bag of values. Every write passes through
`ScenarioSpec` (`backend/app/schemas/scenario_spec.py`), which forbids unknown
keys and range-checks every number. JSONB is the storage format; Pydantic is
the schema.

`spec_version` records which revision of that schema produced the stored
document, so a future schema change can migrate old rows rather than guess at
their shape. It is currently `2`: v2 added the optional `tags` and
`code_mixing` fields, both with defaults, so a stored v1 document still
validates unchanged. No data migration was needed, and a v1 row keeps its
recorded version until it is next written.

### Why `spec` has a GIN index

Tag filtering (`GET /api/v1/scenarios?tag=healthcare`) is a JSONB containment
test — `spec @> '{"tags": ["healthcare"]}'`. B-tree indexes cannot answer
containment, so without a GIN index every tag query is a sequential scan of
the whole table that deserialises each document.

```sql
CREATE INDEX ix_scenarios_spec_gin ON scenarios USING gin (spec);
```

`EXPLAIN` on a tag filter shows a Bitmap Index Scan on this index, which is
the behaviour the index exists to produce.

The index covers the whole `spec` column rather than a `jsonb_path_ops`
expression index on `tags` alone. That is deliberate: later phases will filter
on other parts of the document, and a general index serves those without
another migration. The cost is a larger index and slightly slower writes —
acceptable for a table that is written once per authored scenario and read on
every library query.

This is also why the tag filter is a containment test rather than SQL
generated from a list of `LIKE` patterns: containment requires every requested
tag to be present, which is the semantics the endpoint documents, and it is
the form the index can answer.

### Why `name`, `description` and `language` are duplicated out of the spec

Those three are the fields the API filters, sorts and enforces uniqueness on —
none of which a JSONB document does efficiently. They are a projection of the
spec, written in exactly one place (`_spec_to_columns` in
`scenario_service.py`) so the two cannot drift.

### Why a constraint naming convention

`Base.metadata` carries an explicit `naming_convention`. Without it,
PostgreSQL invents names for unnamed constraints and Alembic cannot reliably
drop them in a downgrade — the usual cause of migrations that only go one way.

### Why enums are CHECK-constrained VARCHARs

A PostgreSQL `ENUM` type cannot have a value removed and needs DDL to add one,
which makes it awkward to migrate. `Enum(..., native_enum=False)` stores a
VARCHAR instead.

`create_constraint=True` is **required, not decorative**: SQLAlchemy defaults
it to `False`, which would leave the column a plain VARCHAR whose allowed
values are enforced only in Python — so any write bypassing the ORM could
store nonsense. A test inserts an invalid status with raw SQL to pin this.

### Why `ON DELETE RESTRICT` on `call_sessions.scenario_id`

Everything cascades from its suite, with one exception: a scenario that has
been exercised by a recorded call cannot simply vanish, or that call's result
becomes uninterpretable. Deleting such a scenario is a deliberate act that
must deal with its history first, so the API returns 409 rather than silently
orphaning results.

### Why UUID primary keys

`default=uuid.uuid4` is a Python-side column default: SQLAlchemy evaluates it
when the INSERT is emitted and sends the value as a bound parameter, so no
`RETURNING` round-trip is needed and no database extension is relied on. Note
the attribute is populated at **flush** time, not at construction.

The column is a native `uuid`, not a string, so comparisons and indexes use 16
bytes rather than 36 characters.

### Why timestamps are `timestamptz`

`DateTime(timezone=True)` stores absolute instants rather than ambiguous
wall-clock readings. Both defaults are evaluated by the database (`now()`), so
timestamps stay consistent even if application servers disagree about the
time.

### Relationship loading

| Relationship | Strategy | Why |
|---|---|---|
| `Scenario.suite` | `joined` | Always needed when a scenario is serialised |
| `TestSuite.scenarios` | `select` (lazy) | No endpoint serialises them inline; the suite detail response uses a SQL `COUNT`, and the scenario list is its own paginated endpoint |
| `TestSuite.test_runs` | `raise_on_sql` | Grows without bound; an accidental access should fail loudly in development rather than quietly degrade in production |
| `CallSession.*`, `ConversationTurn.*` | `raise_on_sql` | Same reasoning |

`passive_deletes=True` lets the database's `ON DELETE CASCADE` do the work
instead of SQLAlchemy loading every child row first.

### Sessions are synchronous

Phase 1 established the `postgresql+psycopg` (sync) URL, Alembic runs
synchronously, and FastAPI runs a `def` handler in a worker thread — so a
synchronous session does not block the event loop. An async engine would add a
second concurrency model, a greenlet dependency and async-aware migrations for
no present benefit. The repository layer is thin enough that switching later
is mechanical.

`get_db` rolls back and closes in a `finally`, so a handler that raises cannot
leak a connection or return one to the pool still inside a transaction.

---

## Migrations

Alembic owns the schema. **The application never calls `create_all()`**, so
what runs in development is the same thing that will run anywhere else.

`alembic.ini` lives in `backend/` rather than the repository root so that it is
present inside the Docker image, which copies only `backend/`. Run Alembic
from that directory.

### Commands

```bash
cd backend

alembic upgrade head           # apply all pending migrations
alembic current                # show the applied revision
alembic history --verbose      # list revisions
alembic downgrade -1           # undo the most recent migration
alembic downgrade base         # undo everything
alembic check                  # fail if models and migrations have drifted
alembic upgrade head --sql     # print the SQL without running it
```

Inside Docker:

```bash
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
```

### Adding a migration

```bash
cd backend
alembic revision --autogenerate -m "short description"
```

Then **read the generated file**. Autogenerate is a starting point, not an
oracle: it misses table and column renames (it emits a drop plus an add, which
loses data), and it cannot know about data backfills.

A `post_write_hooks` entry runs `ruff format` and `ruff check --fix` on the
generated file, so a migration cannot be the one file that fails CI.

Add the new model to `app/models/__init__.py` first, or autogenerate will not
see it.

### The database URL

`env.py` reads the URL from application settings, not from `alembic.ini`, so a
password never has to be written into a committed file and migrations always
target whatever the application itself would connect to.

> **Check the port.** `DATABASE_URL` and `POSTGRES_HOST_PORT` can disagree. If
> they do, `alembic upgrade head` run from the host will connect to whatever
> else is listening on the old port — possibly another project's database.

### Current revisions

| Revision | Description |
|----------|-------------|
| `3e3312d5327a` | Create the suite, scenario and execution tables (initial) |
| `4997650a09c8` | Index `scenarios.spec` with GIN for tag filtering |
| `1c40c48f72cf` | Add `run_evaluations` and `transcript_references` (Phase 11) — two new tables, nothing existing touched |
| `6c64d84df105` | Index `test_runs.created_at` and GIN-index `test_runs.run_metadata` for the Phase 12 reporting queries |
| `05f303520380` | Add `users`, `auth_sessions`, `workspaces`, `workspace_memberships` and `projects` (Phase 14) — five new tables, nothing existing touched |
| `b588560f044d` | Add `test_suites.project_id` (NOT NULL, `ON DELETE RESTRICT`) and make suite names unique per project. Existing suites move to a member-less `legacy` workspace; downgrade refuses if two projects share a suite name |
| `bcf146f6c696` | Add `telephony_calls` (Phase 8): one row per call attempt and its provider events; number stored masked (CHECK), cascades from its conversation |
| `92a1fdd146b8` | Add nullable `scenarios.archived_at`: archival instead of deleting a scenario that recorded runs reference |
| `59b9983c8f1e` | Add `bot_integrations` (bring your own bot): protocol, URL, sealed token and last check per connected bot; cascades from its project |
| `f9e0f1d56bd1` | Add `bot_tests` and nullable `test_runs.bot_test_id` ("Test my bot"); existing rows untouched |
| `c7d14e9a2b60` | Add the `custom` protocol and nullable `bot_integrations.message_format`; existing rows untouched. Downgrade refuses while a `custom` bot exists |
| `d3a8f05b71c4` | Add `bot_integrations.facts`, `[]` for existing rows |
| `b8d36fa1c427` | Tests written for one bot: `bot_test_plans`, nullable `bot_integrations.profile` and `profile_draft`, `bot_tests.plan_id`, `retest_of` and `condition`; existing rows keep their meaning |
| `e4b91c6d82f5` | Add nullable `bot_integrations.bookings_url`, `bookings_credential_sealed` and `bookings_credential_hint`; existing rows untouched |
| `a7c25e90b314` | Add nullable `users.email_verified_at`; existing accounts start unconfirmed, which matters only where the site sends email |

All are reversible. The initial migration's `downgrade()` drops everything in
reverse dependency order and is exercised on every test run, so it is
genuinely reversible rather than one-way; `4997650a09c8` drops its index.

Phase 3 added the `tags` and `code_mixing` fields without a data migration:
they live inside the existing JSONB document and are optional with defaults,
so no existing row had to be rewritten. The only schema change was the
index.

**Phase 4 added no tables, columns or migrations**, and that was a decision
rather than an omission. Speech-to-text is stateless here: a transcript
belongs to a conversation turn, and deciding *which* turn is conversation
orchestration — Phase 9. Adding a `transcripts` table now would mean guessing
its foreign keys before anything writes to it, and a table written by nothing
is schema guesswork that a later phase has to undo.

Two consequences worth knowing. The transcription endpoints opened no
session, so they kept working with PostgreSQL down (until Phase 14, when
authentication made every private route read one). And `TestRun`, `CallSession` and
`ConversationTurn` remain foundational schema with nothing writing to them —
exactly as after Phase 2.
