# Working on the code

Setting up a developer machine, configuration and everyday commands. To only
*run* BhashaBench, follow [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md) instead: it
needs no `.env`.

## Quick start with Docker

This stack reads your `.env` and mounts the code. Its website cannot reach the
API over the Compose network, so run the website on the host (below).

Requires Docker Desktop with Compose v2.

```bash
git clone https://github.com/YushBytes/BhashaBench.git
cd BhashaBench

# 1. Create your environment file.
cp .env.example .env                  # PowerShell: Copy-Item .env.example .env

# 2. Set a real SECRET_KEY and POSTGRES_PASSWORD in .env.
#    Generate a secret with:
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 3. Start everything.
docker compose up --build
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |
| API docs (ReDoc) | http://localhost:8000/redoc |
| PostgreSQL | `localhost:5432` |

Compose refuses to start if `POSTGRES_DB`, `POSTGRES_USER` or
`POSTGRES_PASSWORD` is missing from `.env`, rather than falling back to a
default password.

```bash
docker compose ps                    # status, including health
docker compose logs -f backend       # follow backend logs
docker compose down                  # stop, keep the database volume
docker compose down -v               # stop and delete the database volume
```

The database volume `bhashabench-postgres-data` persists across `down`/`up`.
Note that PostgreSQL only applies `POSTGRES_PASSWORD` when the volume is first
initialised; changing it later also requires `docker compose down -v`.

---

## Local installation without Docker

### Backend

Python 3.12 or newer.

```bash
# From the repository root.
python -m venv .venv

# Activate:
.venv\Scripts\Activate.ps1           # Windows PowerShell
source .venv/bin/activate            # macOS / Linux

pip install -r backend/requirements.txt -r backend/requirements-dev.txt

uvicorn app.main:app --reload --app-dir backend
```

### Command-line tools

```bash
pip install -e .                     # installs the `bhashabench` entry point
bhashabench --help
python -m app.cli --help             # equivalent, without installing
```

See [CLI.md](CLI.md).

The API is then on <http://localhost:8000>, with docs at `/docs`.

> `uvicorn` is installed **without** the `[standard]` extra. Those extras
> compile from source on the newest CPython releases, which breaks a plain
> `pip install` on many machines. Plain Uvicorn serves correctly; `--reload`
> falls back to polling-based file watching.

### Frontend

Node.js 20 or newer.

```bash
cd frontend
npm install
npm run dev
```

The website is then on <http://localhost:3000>. The browser calls only the
website's own address; `/api/v1` is forwarded to `BACKEND_URL`.

### Database only

To run just PostgreSQL while developing the backend on the host:

```bash
docker compose up -d db
```

---

## Environment configuration

Copy `.env.example` to `.env` and edit it. **`.env` is git-ignored and must
never be committed.**

`.env.example` documents the full configuration surface, including variables
that later phases will consume. Only the variables below are read by code
today; the rest are declared so the surface is stable, and are inert until
their phase lands.

### Read by the application today

| Variable | Purpose | Default |
|----------|---------|---------|
| `APP_ENV` | `development`, `staging`, `production` or `test`. Non-development values disable OpenAPI docs and reject a placeholder `SECRET_KEY`. | `development` |
| `APP_VERSION` | Version reported by the API | `0.1.0` |
| `SECRET_KEY` | Signing key; must be overridden outside development | placeholder |
| `DATABASE_URL` | SQLAlchemy-style URL. **Its port must match `POSTGRES_HOST_PORT`** or host-side tooling, including `alembic upgrade head`, will connect to whatever else is on the old port | local Postgres |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Consumed by the Compose `db` service | — |
| `CORS_ORIGINS` | Comma-separated allowed browser origins | `http://localhost:3000` |
| `BACKEND_URL` | Where the frontend's server reaches the backend: the `/api/v1` proxy target and server-component fetches. Compiled into the rewrites at `next build` | `http://localhost:8000` (`http://backend:8000` in Compose) |
| `NEXT_PUBLIC_API_BASE_URL` | Host-reachable backend URL for the public site's API-docs link | `http://localhost:8000` |
| `CALLER_PROVIDER` | Caller strategy. `deterministic` (a rule engine) or `sarvam` (a Sarvam model with the rule engine as fallback; offline-tested only, and unable to make a live call while live calls are unauthorised). `evon` is refused by name | `deterministic` |
| `SARVAM_API_KEY` | Sarvam key, sent as `api-subscription-key`. Not needed, and not used, while live calls are off | _empty_ |
| `SARVAM_API_BASE_URL` | Sarvam REST base URL; must be https | `https://api.sarvam.ai` |
| `CALLER_LLM_MODEL` | `sarvam-105b` or `sarvam-105b-conversations`. Required for `CALLER_PROVIDER=sarvam`; there is no default model | _empty_ |
| `CALLER_LLM_LIVE_CALLS_ENABLED` | Operator switch for live language-model calls. Necessary and **not sufficient**: `LIVE_CALLS_AUTHORISED` in `app/caller/llm/budget.py` is a constant, is `False`, and no setting changes it | `false` |
| `CALLER_LLM_LIVE_BUDGET_INR` | Total rupees live calls may commit across all runs and restarts. Values above 100 are rejected | `0` |
| `CALLER_LLM_BUDGET_LEDGER_PATH` | The spending ledger; `storage/` is git-ignored | `storage/llm-budget/ledger.json` |
| `CALLER_LLM_MAX_COST_PER_RUN_INR` | Most one conversation may commit, worst case | `5` |
| `CALLER_LLM_COST_MARGIN` | Fraction added to the vendor's GST-exclusive prices. A project allowance, not a vendor figure | `0.18` |
| `CALLER_LLM_MAX_OUTPUT_TOKENS` / `CALLER_LLM_MAX_PROMPT_TOKENS` | Per-turn token limits; the prompt is measured as an upper bound, not a tokenizer count | `300` / `8000` |
| `CALLER_LLM_MAX_ATTEMPTS` | Total requests for one turn, counting every kind of failure, before the rule engine takes it | `2` |
| `CALLER_LLM_REQUEST_TIMEOUT_SECONDS` | Ceiling on one language-model request | `30.0` |
| `CALLER_LLM_TEMPERATURE` | Always sent explicitly; the vendor's documented default is contradictory | `0.5` |
| `CALLER_LLM_SEED` | Optional seed. Best-effort by the vendor's description; recorded as sent, never as honoured | _unset_ |
| `CALLER_LLM_REASONING_EFFORT` | `low`/`medium`/`high`/`max` for `sarvam-105b`; empty disables reasoning. Must be empty for the conversations model | _empty_ |
| `CALLER_MAX_TURNS` | Ceiling on conversation turns, on top of the scenario's own `goal.max_turns`. The lower wins | `20` |
| `CALLER_MAX_CLARIFICATIONS` | How often the caller presses for a usable answer before closing as no progress | `2` |
| `CALLER_MAX_MESSAGE_CHARS` | Longest caller utterance accepted from a provider | `600` |
| `CALLER_TURN_TIMEOUT_SECONDS` | Ceiling on one full turn, synthesis and transcription included | `90.0` |
| `CALLER_AUDIO_STORAGE_DIR` | Conversation audio directory; `storage/` is git-ignored | `storage/caller-audio` |
| `CALLER_SYNTHESISE_AUDIO` | Synthesise caller audio per turn. Off deliberately — with `SPEECH_PROVIDER=timbre` every turn is a billable call. The pipeline forces it on for runs that move audio | `false` |
| `PIPELINE_BOT_ADAPTER` | Default bot adapter. `scripted` and `manual` send nothing anywhere, which is why one is the default; `http` must be chosen per run | `scripted` |
| `BOT_HTTP_BASE_URL` | Base URL of a bot speaking `bhashabench-text-bot/1` (`docs/guides/BOT_PROTOCOL.md`) | empty |
| `BOT_HTTP_TOKEN` | Bearer token for that bot. Never commit a value | empty |
| `BOT_HTTP_ALLOWED_HOSTS` | Comma-separated hosts the `http` adapter may contact, exactly or `*.suffix`. Empty refuses every host | empty |
| `BOT_HTTP_ALLOW_LOOPBACK` | Permit a loopback bot (the local reference bot). Refused when `APP_ENV` is staging or production | `false` |
| `BOT_HTTP_ALLOW_PRIVATE` | Permit a bot on a private network range | `false` |
| `BOT_HTTP_ALLOW_PLAIN_PRIVATE` | Accept plain `http`/`ws` to a private-network bot (the local Docker stack's reference bot). Does not make private addresses reachable; refused when `APP_ENV` is staging or production | `false` |
| `BOT_HTTP_TIMEOUT_SECONDS` | Ceiling on one request to the bot | `10` |
| `BOT_VOICE_SILENCE_SECONDS` | How long a connected voice bot may stay silent before the turn counts as saying nothing | `5` |
| `LOCAL_VOICE_URL` | Where `voice_service` runs on this machine, for the `local` speech and transcription providers (`docs/guides/VOICE.md`) | empty |
| `BOT_HTTP_MAX_ATTEMPTS` | Requests per turn, counting retries | `2` |
| `PIPELINE_FIXTURE_AUDIO_PATH` | WAV the `scripted` adapter replays as every bot reply. Unset, a scripted audio run fails on turn 0 | _unset_ |
| `PIPELINE_FIXTURE_BOT_TEXT_PATH` | Bot replies as text, one per line, for `offline_simulation` with the `scripted` adapter. Unset, such a run fails on its first bot turn | _unset_ |
| `METRICS_TOKEN` | Bearer token for `GET /metrics` (Prometheus text); empty turns the endpoint off | empty |
| `LOG_FORMAT` | `text`, or `json` for one object per line with the request id | `text` |
| `RATE_LIMIT_REQUESTS_PER_MINUTE` / `RATE_LIMIT_LOGINS_PER_MINUTE` | Per-client limits on `/api/` and on login (also per email); 429 with `Retry-After`; 0 disables | `600` / `10` |
| `TRUST_FORWARDED_FOR` | Key rate limits by `X-Forwarded-For`; only behind a proxy that overwrites it | `false` |
| `BOT_WS_URL` | ws:// or wss:// URL of a bot speaking `bhashabench-voice-bot/1` for the `ws_voice` adapter (token and host allowlist shared with `http`) | empty |
| `PIPELINE_RECOVERY_INTERVAL_SECONDS` | How often the server closes runs left in flight with nothing executing them; 0 disables | `300` |
| `PIPELINE_RUN_TIMEOUT_SECONDS` | Wall-clock ceiling on one run | `600.0` |
| `PIPELINE_MAX_CONCURRENT_RUNS` | Bounds provider spend and memory. Enforced per process: `POST /start` answers 503 beyond it rather than queueing | `2` |
| `PIPELINE_NOISE_SEED` | Default degradation seed, fixed so a run is reproducible | `42` |
| `PIPELINE_NOISE_PROFILE` | Profile for runs that name none; a scenario's own wins | `clean` |

### Declared for later phases

| Variable | Phase |
|----------|-------|
| `TRANSCRIPTION_PROVIDER`, `TRANSCRIPTION_TIMEOUT_SECONDS`, `TRANSCRIPTION_MAX_ATTEMPTS`, `TRANSCRIPTION_MAX_UPLOAD_BYTES`, `TRANSCRIPTION_LIVE_TESTS` | 4 |
| `GNANI_API_KEY`, `GNANI_API_BASE_URL` | 4–5 |
| `GNANI_STT_MODEL` | 4 |
| `SPEECH_PROVIDER`, `SPEECH_TIMEOUT_SECONDS`, `SPEECH_MAX_ATTEMPTS`, `SPEECH_MAX_TEXT_CHARS`, `SPEECH_LIVE_TESTS`, `GNANI_TTS_MODEL`, `GNANI_TTS_VOICE` | 5 |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | 8 |
| `PUBLIC_BASE_URL` | 8 |
| `ALLOWED_BOT_NUMBERS`, `MAX_CALLS_PER_RUN`, `MAX_MINUTES_PER_DAY`, `MAX_CONCURRENT_CALLS` | 8 |
| `AUDIO_STORAGE_PATH`, `NOISE_MASTER_SEED` | superseded by `CALLER_AUDIO_STORAGE_DIR` and `PIPELINE_NOISE_SEED` in Phase 7 |
| `JUDGE_RETRIES`, `PASS_THRESHOLD` | not adopted in Phase 11: the judge's attempt limit is a call argument capped at 3, and the verdict is a conjunction of criteria, so there is no threshold to set |

No endpoint paths, authentication schemes or request parameters for
third-party providers are assumed anywhere in this repository. Those are
written in the phase that integrates each provider, against its real
documentation.

---

## Development commands

Run from the repository root with the virtual environment active.

### Backend

```bash
pytest                               # run all tests
pytest -v                            # verbose
pytest backend/tests/test_health.py  # one module
pytest -k config                     # match by name

ruff check .                         # lint
ruff check --fix .                   # lint and autofix
ruff format .                        # format
ruff format --check .                # verify formatting without writing

uvicorn app.main:app --reload --app-dir backend
```

Both Ruff commands are run **from the repository root**, and their scope is
the project's tracked Python source — currently 140 files. The scope is set in
`pyproject.toml` and is therefore identical locally and in CI; there is no
second, differently-scoped invocation anywhere.

Two exclusions are deliberate and worth knowing about:

- **Markdown is not in scope.** Ruff's default `include` carries `*.md` and so
  formats the Python code blocks inside documentation. That made
  `ruff format --check .` a gate over prose — the eleven files in `docs/`
  counted as eleven "Python" files, and editing a code sample could fail the
  check with no Python touched. `include` is set explicitly without `*.md`.
- **`.agents/` and `.claude/` are excluded.** They are untracked local agent
  tooling inside the working tree, and contributed 79 files to the count,
  making the figure a property of one machine rather than of the repository.

The invariant to check if you change this: Ruff's file scope should equal
`git ls-files "*.py"` plus `pyproject.toml`, which Ruff lints for schema
validity.

```bash
ruff check . --show-files   # the exact set Ruff considers
git ls-files "*.py"         # what it should be, plus pyproject.toml
```

### Migrations

Run from `backend/`, where `alembic.ini` lives.

```bash
cd backend

alembic upgrade head                 # apply pending migrations
alembic current                      # show the applied revision
alembic history --verbose            # list revisions
alembic downgrade -1                 # undo the most recent migration
alembic check                        # fail if models and migrations drifted
alembic revision --autogenerate -m "description"
alembic upgrade head --sql           # print the SQL without running it
```

Add new models to `app/models/__init__.py` first, or autogenerate will not see
them. Read every generated migration: autogenerate misses renames and cannot
know about data backfills. See [`docs/architecture/DATABASE.md`](../architecture/DATABASE.md).

### Frontend

```bash
cd frontend
npm run dev                          # dev server with hot reload
npm run build                        # production build
npm run start                        # serve the production build
npm run lint                         # ESLint
npm run typecheck                    # tsc --noEmit
npm test                             # lib/ unit and drift tests
npm run test:components              # component tests (vitest, jsdom)
```

### Docker

```bash
docker compose config --quiet        # validate docker-compose.yml
docker compose up -d --build         # rebuild and start detached
docker compose exec backend pytest   # run tests inside the container
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
docker compose exec db psql -U bhashabench -d bhashabench
```
