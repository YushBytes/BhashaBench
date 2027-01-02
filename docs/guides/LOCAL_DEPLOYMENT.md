# Running BhashaBench locally on Windows

The whole application on your own machine, at zero cost: no server, no
domain, no API credits, no credentials. Seven containers on a private Docker
network:

| Service | What it is | Reachable at |
|---------|------------|--------------|
| `frontend` | Next.js web app (production build) | <http://localhost:3000> |
| `backend` | FastAPI API, background run worker, recovery loop | <http://localhost:8000> |
| — API documentation | Swagger UI / ReDoc | <http://localhost:8000/docs> · <http://localhost:8000/redoc> |
| `db` | PostgreSQL 16 | not published; only the containers reach it |
| `migrate` | applies database migrations, then exits | — |
| `reference-bot` | the repository's test bot (text and voice protocols) | not published |
| `clinic-bot` | a demo clinic website with an AI chatbot | <http://localhost:8095> |
| `practice-bots` | three small AI chatbots, each with a twin broken on purpose | <http://localhost:8097> |

Everything is bound to `127.0.0.1`, so other machines on your network
cannot reach it.

## What is real and what is simulated

Read this before drawing conclusions from a run.

- **Real:** accounts, sessions, workspaces, roles, scenarios, suites, the run
  engine and its background worker, the caller's rule engine, audio
  degradation, storage of every turn's audio and the full recording, signed
  audio links, evaluation, analytics, comparison and exports.
- **Simulated, and labelled on every run:** speech-to-text and text-to-speech
  are the offline `fake` providers (`stt_provider: fake`,
  `tts_provider: fake`). The transcripts are scripted, not recognised. No
  accuracy figure from this stack describes Gnani or any other engine.
- **The AI:** the tests, the AI customer and the AI part of the judging run on a
  real model in Ollama on your computer. Without Ollama only the ready-made tests
  work, and they use no AI.
- **The bot:** `scripted` runs use fixture audio or text and report
  `bot_audio_externally_received: false`. `text_bot_test` and
  `external_bot_test` talk to `reference-bot`, a real separate process with
  scripted replies. It shows that the platform drives an external bot. It
  says nothing about how well any production bot behaves.
- **Not available:** telephony (`TELEPHONY_TEST` cannot be created; the
  `mock` provider places no call), the Sarvam language-model caller (live
  calls are disabled in code), and Gnani Evon (no published API; see
  `docs/architecture/CALLER.md`).

The stack reads **no `.env` file**, so it cannot pick up a provider key and
cannot make a paid request.

## 1. Prerequisites (once)

1. **Windows 10 22H2 or Windows 11**, 8 GB RAM or more, about 6 GB free disk.
2. **Docker Desktop** (free for personal use, education and small
   businesses): <https://www.docker.com/products/docker-desktop/>. Install
   it with the WSL 2 backend (the default), restart if asked, start Docker
   Desktop, and wait until it says *Engine running*.
3. **Git for Windows**: <https://git-scm.com/download/win>.
4. Optional: **Python 3.10+** to run the end-to-end check (`py --version`).

Check in PowerShell:

```powershell
docker version
docker compose version
git --version
```

## 2. Get the code: outside OneDrive

**Do not build from a folder that OneDrive syncs** (for example
`Desktop` or `Documents` when OneDrive backup is on). OneDrive turns files
into cloud placeholders that Docker cannot read, and the build fails with
`invalid file request`. Use a plain folder:

```powershell
New-Item -ItemType Directory -Force C:\dev | Out-Null
Set-Location C:\dev
git clone https://github.com/YushBytes/BhashaBench.git
Set-Location C:\dev\BhashaBench
```

If you already have a copy inside OneDrive, clone a second one here. Do not
move the OneDrive one.

## 3. Start it

```powershell
Set-Location C:\dev\BhashaBench
docker compose -f docker-compose.local.yml up --build -d
```

The first build takes several minutes (it downloads base images and
installs dependencies); later starts take seconds. Watch it come up:

```powershell
docker compose -f docker-compose.local.yml ps
```

It is ready when `backend` and `frontend` show `healthy` and `migrate`
shows `exited (0)`. Then:

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/health | ConvertTo-Json -Depth 4
Start-Process http://localhost:3000
```

The health response lists the database as `ok`. Speech and transcription
are reported as the offline fakes, and that is expected here.

## 4. First use

1. Open <http://localhost:3000> and choose **Create account**: name, email and
   a password of 12+ characters.
2. **Connect a bot.** To try the practice bot that ships with the stack, enter
   the link `http://reference-bot:8090` and the bot API key
   `bhashabench-local-reference-bot`, and keep both languages.
3. Click **Test my bot**. Ten conversations run in under a minute. The practice
   bot fails two on purpose: for appointments and enquiries it does not
   understand an unclear request, for tables it does not follow mixed Hindi and
   English, and for complaints it turns away a caller with no order number.
4. Open a failed conversation to read exactly what was said.

**A real AI chatbot to test (optional, free).** <http://localhost:8095> is a demo
clinic website. A model in Ollama writes every reply, so unlike the practice bot
nobody decided in advance what it gets wrong. Chat with it, then connect it:

| Field | Value |
|-------|-------|
| What kind of bot is it? | Chatbot |
| Link | `http://clinic-bot:8095/chat` |
| API key | Leave it empty |
| Advanced settings, link to your booking list | `http://clinic-bot:8095/bookings` |

A test takes several minutes, because the model runs on your computer.

**Tests written for one bot (free).** Needs Ollama too. Connect a practice bot:

| Field | Value |
|-------|-------|
| What kind of bot is it? | Chatbot |
| Link | `http://practice-bots:8097/clinic-faulty/chat` |
| API key | Leave it empty |

BhashaBench works out the message format itself. If it cannot, it opens
**Advanced settings** and asks for an example message.

The names are `clinic`, `shop` and `library`, each also with `-faulty`. What
each one gets wrong is in `backend/practice_bots/businesses.py`. How the tests
are made: [GENERATED_TESTS.md](../evaluation/GENERATED_TESTS.md).

**AI opinions (optional, free).** With [Ollama](https://ollama.com) running on
the same computer and a model installed (`ollama pull qwen3.5:4b`, about 3.3 GB),
a finished conversation has an **Ask the AI** button. It takes one to several
minutes on a laptop. Another installed model: set `OPINION_MODEL` before
starting the stack. To hide it: `OPINION_OLLAMA_URL=""`.

**Voice bots (optional, free, English and Hindi).** Needs a one-time setup:
[VOICE.md](VOICE.md).

Scenario authoring, analytics and comparison have no screen; use
the API (<http://localhost:8000/docs>) or the `bhashabench` command line.

## 5. Verify the whole workflow automatically

With the stack running and Python installed:

```powershell
Set-Location C:\dev\BhashaBench
py scripts\local_e2e.py            # about 70 checks, 2-3 minutes
py scripts\local_e2e.py --restart  # also restarts db and backend mid-way
```

It signs up throwaway accounts (`e2e-…@example.test`) and goes through every
step above through the real HTTP surface: all four modes, background
execution, recordings, signed links, evaluation, analytics, comparison,
exports, roles, and workspace isolation of runs and analytics. `--restart`
also restarts the `db` and `backend` containers and checks that the run, its
recording, its evaluation and the signed-in session all survived. It prints
`PASS`/`FAIL` per check and exits non-zero on any failure. It leaves its data
in place, so you can look at it in the UI. Delete it with the reset in
section 9 if you want a clean slate.

## 6. Stop, restart, update

```powershell
# Stop (data is kept)
docker compose -f docker-compose.local.yml down

# Start again
docker compose -f docker-compose.local.yml up -d

# Restart one service
docker compose -f docker-compose.local.yml restart backend

# Logs (Ctrl+C to stop following)
docker compose -f docker-compose.local.yml logs -f backend

# Update to the latest code
git pull
docker compose -f docker-compose.local.yml up --build -d
```

Migrations run automatically on every start. On an up-to-date database
they change nothing.

## 7. Where the data lives

Two named Docker volumes, which survive `down`, restarts and rebuilds:

| Volume | Holds |
|--------|-------|
| `bhashabench-local_postgres_data` | the database |
| `bhashabench-local_artefacts` | turn audio and full recordings |

```powershell
docker volume ls --filter name=bhashabench-local
```

Recordings are served only to a signed-in member of the run's workspace,
or through a signed link that expires within 15 minutes.

## 8. Backup and restore

Back up the database to a file in the current folder:

```powershell
docker compose -f docker-compose.local.yml exec -T db pg_dump -U bhashabench -d bhashabench --format=custom > bhashabench.dump
```

Back up the audio:

```powershell
docker run --rm -v bhashabench-local_artefacts:/data -v ${PWD}:/backup alpine tar czf /backup/artefacts.tgz -C /data .
```

Restore (this **replaces** the database's contents with the backup's):

```powershell
docker compose -f docker-compose.local.yml stop backend frontend
Get-Content -AsByteStream bhashabench.dump | docker compose -f docker-compose.local.yml exec -T db pg_restore -U bhashabench -d bhashabench --clean --if-exists
docker run --rm -v bhashabench-local_artefacts:/data -v ${PWD}:/backup alpine tar xzf /backup/artefacts.tgz -C /data
docker compose -f docker-compose.local.yml up -d
```

(`-AsByteStream` needs PowerShell 7. In Windows PowerShell 5.1, run the
restore line from Git Bash instead, as
`docker compose -f docker-compose.local.yml exec -T db pg_restore -U bhashabench -d bhashabench --clean --if-exists < bhashabench.dump`.)

## 9. Reset to empty (deletes everything)

This deletes every account, run and recording in the local stack and
cannot be undone. Back up first if you want any of it.

```powershell
docker compose -f docker-compose.local.yml down -v
docker compose -f docker-compose.local.yml up -d
```

## 10. Changing the local passwords (optional)

The database password, signing key and bot token in
`docker-compose.local.yml` are local-only defaults. They protect containers
that nothing outside your machine can reach, so they are not secrets. **Never
reuse them on a server.** To use your own, set them before starting. The
database password takes effect only on a fresh database (after a reset):

```powershell
$env:LOCAL_DB_PASSWORD = "your-own-value"
$env:LOCAL_SECRET_KEY  = "another-long-random-value"
$env:LOCAL_BOT_TOKEN   = "a-token-of-16-or-more-characters"
docker compose -f docker-compose.local.yml up -d
```

Changing `LOCAL_SECRET_KEY` invalidates every outstanding signed audio link.
Sessions are unaffected.

## 11. Different ports

If 3000 or 8000 is taken:

```powershell
$env:FRONTEND_HOST_PORT = "3100"
$env:BACKEND_HOST_PORT  = "8100"
docker compose -f docker-compose.local.yml up -d
```

The browser only ever calls the frontend's own origin, which forwards
`/api/v1` inside the Docker network. The backend refuses a cookie-signed
write from any origin it does not list (protection against cross-site
request forgery), so its allowed origins follow `FRONTEND_HOST_PORT`
automatically: `localhost:<port>` and `127.0.0.1:<port>`. Set the variables
in the same PowerShell window you run `docker compose` from, and every time:
a later `up` without them moves the frontend back to 3000. Then run the
check against the new ports:

```powershell
py scripts\local_e2e.py --frontend http://127.0.0.1:3100 --backend http://127.0.0.1:8100
```

## 12. Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| `invalid file request` during build | The folder is synced by OneDrive. Clone to `C:\dev` (section 2). |
| `error during connect` / `cannot find the file specified` | Docker Desktop is not running. Start it and wait for *Engine running*. |
| `port is already allocated` | Another program uses 3000 or 8000. Use section 11, or stop the other program. |
| `backend` stays `starting`/`unhealthy` | `docker compose -f docker-compose.local.yml logs backend migrate`. A failed migration is shown there. |
| Sign-in says the session expired | Sessions end after the idle timeout. Sign in again. |
| Forgot a password | This stack sends no email. Print a reset link: `docker compose -f docker-compose.local.yml exec backend python -m app.cli users reset-link --email you@example.com`. |
| A run fails with `no reply for turn 0` | The `scripted` adapter has no fixtures. That happens only outside this stack, which sets them. |
| `text_bot_test` or `ws_voice` shows *Not configured* | The backend did not get the reference-bot settings. Make sure you started `docker-compose.local.yml`, not `docker-compose.yml`. |
| Connecting a practice bot shows *The API returned 500* | The AI model was still loading, and the website waits at most 30 seconds. Press **Connect** again. |
| Slow first build | Normal: the base images and dependencies are downloaded once. |

## 13. Running the developer test suites

These need Python 3.12 and Node 22 on the host, and use the development
compose file's database. See [TESTING.md](TESTING.md). In short:

```powershell
Copy-Item .env.example .env        # once; then set the POSTGRES_* values in it
docker compose up -d db
py -m pip install -r backend\requirements-dev.txt
py -m pytest
npm --prefix frontend ci
npm --prefix frontend test
```

## 14. Making it public later

This guide stops at your machine. Exposing it on the internet takes a server,
a domain, TLS, real secrets and `APP_ENV=production`. Production refuses the
fake providers, so it also needs real provider credentials. See
`docs/guides/DEPLOYMENT.md` for the runbook and the priced list.
