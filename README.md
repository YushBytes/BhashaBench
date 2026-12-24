# BhashaBench

**Find out where your chatbot fails, before your customers do.**

Connect a chatbot, click **Test my bot**, and BhashaBench talks to it as a
caller would, in Hindi and English. You get one page: how many conversations
failed, what went wrong, and the exact words of each conversation. Fix the
bot, test again, and see what changed.

## What works today

- **Text chatbots that book appointments or tables, take order complaints, or
  collect enquiries for a call back.** Ten
  conversations for each: five situations (a simple request, everything said at
  once, mixed Hindi and English, an unclear request, a missing detail) in two
  languages.
- **Wrong days, times and facts.** A booking made for another day or time
  fails. Add questions your bot must get right, such as prices or opening
  hours, and each test asks them and checks the answer.
- **Bookings that were never made.** Give BhashaBench a link to your booking
  list, and it looks there after each conversation. A bot that says "booked"
  and saves nothing, or saves the wrong day, time or name, fails.
- **Your bot as it is.** Paste one example message and one example reply, and
  BhashaBench works out how to talk to it. The
  [connection guide](docs/CONNECT_YOUR_BOT.md) says what is supported.
- **Voice bots, in English and Hindi.** Free tools on your computer speak to the bot and
  listen to it, and you can play each conversation back. See
  [testing a voice bot](docs/VOICE.md).
- **An AI's second opinion, free.** With [Ollama](https://ollama.com) on your
  computer, an open-source model reads a conversation and looks for what fixed
  rules miss. It is shown as an
  unproven opinion and never changes a result.

**Not yet:** phone calls, Hindi voice bots, bots that stream their replies,
other kinds of bot, and other languages. The order they come in is in the [plan](docs/ONE_CLICK_TEST_PLAN.md).

**What a result means.** A pass means the bot told the caller the request
was done. Without a link to your booking list, it does not prove that it
really was. Nor does it prove that facts you did not list are true, or how the
bot would sound. A conversation that broke through *our* fault is shown as
"not judged", never as the bot's failure. The callers' Hindi has not been
reviewed by a fluent speaker yet.

The backend also holds an engine the website does not expose: 13 languages,
simulated phone-line noise, scenario authoring, analytics and run comparison, through the API and the
`bhashabench` command line. What each part does, and what has never been
verified against a live service, is in the [roadmap](docs/DEVELOPMENT_ROADMAP.md).

---

## Try it on your computer

One command runs everything: website, API, database and a practice bot to
test. It needs only Docker Desktop, reads no `.env`, needs no API key, and
cannot make a paid request.

```powershell
# Clone OUTSIDE OneDrive: Docker cannot read OneDrive placeholder files.
git clone https://github.com/YushBytes/BhashaBench.git C:\dev\BhashaBench
Set-Location C:\dev\BhashaBench
docker compose -f docker-compose.local.yml up --build -d
```

Open <http://localhost:3000>, create an account, and connect the practice bot:

| Field | Value |
|-------|-------|
| Link | `http://reference-bot:8090` |
| Bot API key | `bhashabench-local-reference-bot` |

It fails two of the ten conversations on purpose, so you can see what a
problem looks like. For a bot that is not scripted, test the
[demo clinic website](docs/LOCAL_DEPLOYMENT.md) at <http://localhost:8095>, whose
chatbot is a free AI model (needs Ollama). API documentation is at <http://localhost:8000/docs>.

```powershell
docker compose -f docker-compose.local.yml down      # keeps every account and result
```

[docs/LOCAL_DEPLOYMENT.md](docs/LOCAL_DEPLOYMENT.md) is the full Windows guide:
persistence, backup, reset and troubleshooting. `py scripts\local_e2e.py`
checks the whole stack through its public interface.

---

## How it works

```
 You ──▶ Website ──▶ API ──▶ Test runner ──▶ Your bot
        (Next.js)  (FastAPI)      │
                       │          ├─ Simulated caller   decides what to say
                       │          ├─ Evaluator          passed, failed, not judged
                       ▼          └─ Findings           what went wrong
                   PostgreSQL
```

The caller and the results follow written rules, not an AI model, so the same
bot gets the same conversation every time. Design decisions are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## What is in this repository

| Folder | What it holds |
|--------|---------------|
| `frontend/` | The website |
| `backend/app/` | The API, the simulated caller, the test runner and the scoring |
| `backend/reference_bot/` | The practice bot, with scripted replies |
| `backend/voice_service/` | The free speech tools for voice bots |
| `backend/clinic_bot/` | A demo clinic website with an AI chatbot to test |
| `backend/alembic/` | Database migrations |
| `backend/tests/` | 3498 tests across 86 modules |
| `scenarios/` | The conversations; `packs/` is what "Test my bot" runs |
| `benchmarks/` | The baseline that stops a change from making results worse |
| `scripts/` | Backup, restore, load test and stack check |
| `docs/` | Everything else, [indexed here](docs/README.md) |

Three Docker files: `docker-compose.local.yml` to try it, `docker-compose.yml` to
work on the code, `docker-compose.prod.yml` for a server.

## Technology stack

| Area | Choice | Version |
|------|--------|---------|
| Backend | Python, FastAPI, Uvicorn | 3.12+, FastAPI 0.162 |
| Validation & config | Pydantic, pydantic-settings | 2.14, 2.16 |
| Persistence | SQLAlchemy (2.0-style typed ORM), Alembic, psycopg | 2.1, 1.20, 3.3 |
| Scenario format | PyYAML (`safe_load` only) | 6.0 |
| Backend tooling | pytest, Ruff | 9.2, 0.17 |
| Frontend | Next.js (App Router), React, TypeScript | 16.4, 19.3, 5.x |
| Styling | Tailwind CSS | 4.x |
| Frontend tooling | ESLint (`eslint-config-next`) | 9.x |
| Database | PostgreSQL | 16 |
| Containers | Docker Compose | v2+ |

## Where to read next

- **Connect your own bot:** [docs/CONNECT_YOUR_BOT.md](docs/CONNECT_YOUR_BOT.md)
- **Work on the code:** [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), then
  [CONTRIBUTING.md](CONTRIBUTING.md)
- **Use the API:** [docs/API.md](docs/API.md) or the [command line](docs/CLI.md)
- **Put it on a resume:** [docs/PORTFOLIO.md](docs/PORTFOLIO.md)
- **Status and plans:** [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md)

## Rights

A portfolio project by [YushBytes](https://github.com/YushBytes). The code is here
to be read; it is not open source. All rights reserved.
