# CLAUDE.md

Working rules for AI coding agents in this repository. Read this first, then
the section of [ENGINEERING_RULES.md](docs/architecture/ENGINEERING_RULES.md)
for the subsystem you are about to change: it says which details are easy to
break, and why.

## What this is

BhashaBench tests existing chatbots and voice bots. It does not build them. An
owner connects a bot and describes it; BhashaBench writes tests, plays the
customer, judges the replies and shows the evidence.

**Status:** a working local MVP, accepted by the owner on 2027-01-01. It is not
released and not publicly deployed. What works and what does not is in the
[README](README.md); how it was built is in the [archive](docs/archive/).

**Proprietary, all rights reserved.** Add no open-source licence, contribution
guide or community material. Do not change the repository's visibility, publish
a release or deploy without the owner's approval. Keep third-party terms: Piper
(GPL-3.0) and the Hindi `rohan` voice (no redistribution) never enter the
repository or its images ([VOICE.md](docs/guides/VOICE.md#licences)).

## The two rules that matter most

1. **Never claim something works when it does not.** Report what is missing as
   `degraded`, `unavailable` or `planned`, with a reason. Never show invented data.
2. **Never commit a secret.** `.env` is git-ignored. Credentials never go into a
   tracked file, `.env.example`, a log line or an API response.

## Needs the owner's explicit approval

- **A live provider call.** No Sarvam, Gnani or telephony request, in tests, CI or
  by hand. `LIVE_CALLS_AUTHORISED` in `app/caller/llm/budget.py` stays `False`.
  Gnani stays off; its key is treated as stolen until the owner replaces it.
- **Spending.** Write down the price and stop.
- **`.env`.** Never read, print or edit it.
- **Deleting user data**, including the local Docker volumes.

## Layering

```
api/           HTTP only: routing, status codes, request and response shapes
services/      business rules; raise domain errors, never HTTPException
repositories/  every SQL statement; take a Session, never commit
models/ schemas/ db/        ORM, Pydantic, engine and session
generation/                 profile and tests written from a description
caller/                     the simulated customer: rules, and LLM clients
pipeline/                   the run engine, bot adapters, audio degradation
evaluation/                 fixed checks, and the AI judge with its proof rules
transcription/ speech/      one adapter per vendor, in `providers/`
telephony/ storage/ auth/   mocked calls, blob storage, sessions and roles
```

- A route holds no `select()`, and a service holds no HTTP. The service owns the
  transaction. `app/main.py` maps domain errors to status codes.
- A vendor's wire format appears only in its own adapter.
- Every private route declares its access check. Another workspace's resource is
  a 404, never a 403.
- `app/core/languages.py` is the only list of languages.
- `frontend/lib/api/client.ts` is the only frontend module that calls the API.
- Alembic owns the schema. Add new models to `app/models/__init__.py` and run
  `alembic check`.
- YAML is parsed with `yaml.safe_load` only, within its size and depth limits.

## The judge

- The model that words a test never decides what is right: that comes from the
  profile the owner approved.
- Compare by rule whatever can be compared. Ask the AI the rest, and accept "the
  bot did that" only with the reply that proves it. Otherwise the answer is "not
  clear".
- A failure of ours is "not judged". It never counts against the bot.
- **Never tune on a `held_out*` set** in `benchmarks/checks/`. A change to a prompt
  or a rule is measured again and written into
  [GENERATED_TESTS.md](docs/evaluation/GENERATED_TESTS.md), bad results included.
- An edited test pack gets a new `version`; results are compared within one version.

## Checks before a push

```bash
pytest                                      # 3649 collected; 41 live ones are skipped
ruff check . && ruff format --check .       # Ruff 0.17, from the repository root
npm --prefix frontend run typecheck && npm --prefix frontend run lint
npm --prefix frontend test && npm --prefix frontend run test:components
python scripts/api_surface.py               # never count endpoints by hand
```

- Database tests need PostgreSQL (`docker compose up -d db`). Do not let them skip.
- `filterwarnings = ["error"]`: fix the cause of a new warning, do not widen the filter.
- Every behaviour change needs a test that can fail. Never `assert True`.
- Import the `TestSuite` and `TestRun` models under another name in a test module,
  or pytest tries to collect them.
- Ruff covers tracked Python files only, on purpose. Do not add `*.md` to its scope.

## Local environment

- Run Docker builds from a folder that OneDrive does not sync.
- `DATABASE_URL`'s port must match `POSTGRES_HOST_PORT`. Run Alembic from `backend/`.
- The local stack reads no `.env`: [LOCAL_DEPLOYMENT.md](docs/guides/LOCAL_DEPLOYMENT.md).

## Git

- Work on `main` in small, finished units. Use Conventional Commits and say **why**
  in the body.
- Stage explicit paths, never `git add .`. Local agent tooling (`.agents/`,
  `.claude/`, `skills-lock.json`) is never committed.
- Push only verified work, then confirm `HEAD` equals `origin/main` and that all
  five CI jobs passed on that commit.
- Never force-push or rewrite pushed history. Undo with `git revert`.
- Never create a commit, issue or release to look active.

## Documentation

The index is [docs/README.md](docs/README.md). Change a document in the same commit
as the behaviour it describes. Three things go stale easily:

| When | Also update |
|------|-------------|
| An endpoint is added or removed | `docs/guides/API.md` and its counts, from `scripts/api_surface.py` |
| A test is added or removed | The counts in `README.md`, `docs/guides/TESTING.md` and this file, from `pytest --collect-only -q` |
| A file in `scenarios/` changes | The generated bundle (command in `scenarios/README.md`); a test fails if it is stale |
