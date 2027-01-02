# BhashaBench

> A chatbot that works in a demo can still fail a real customer. BhashaBench tests
> a chatbot or voice bot you **already have**: it writes tests from your description,
> plays the customer in English, Hindi or a mix, and shows what went wrong in the
> bot's own words. It does not build bots.

![Connecting a bot, describing it, running tests, reading a failure and testing the repaired bot](docs/demo.gif)

*A real run on a practice bot that is broken on purpose, using a free AI model on one
laptop. Waiting is cut and some steps are sped up.*

**Live demo:** none. BhashaBench runs on your own computer and is not deployed
publicly. [Start it here](#getting-started).

[![ci](https://github.com/YushBytes/BhashaBench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/YushBytes/BhashaBench/actions/workflows/ci.yml)

## The problem

Customers leave out their phone number, change the day, mix two languages, and
ask for things a bot must not do. Developers cannot think of every case, and
checking by hand is slow, differs from person to person and is hard to repeat after
each change. BhashaBench turns what the bot *should* do into tests, holds the
conversations, and repeats them after a fix to show what changed.

## Features

- **Connect with a name and a link**, plus a key if the bot needs one. For common
  JSON chat APIs the message format is found automatically.
- **Describe the bot in plain words.** An AI sorts that into tasks, facts, rules and
  things it must never do. You correct it before it is used.
- **Get 10, 25 or 50 tests** made for that bot. Read, edit or remove any of them.
- **A customer that reacts** to what the bot says: confused, impatient, leaving
  things out, changing their mind, not taking no for an answer.
- **Failures with evidence:** what was expected, what happened, the exact reply, how
  serious it is and what to try. Unclear results say "not clear".
- **Test again** on the same scenarios and see what is fixed and what newly fails,
  or ask for more tests around one weak spot.
- **Scripted test sets** for appointments, tables, complaints and enquiries. They use
  no AI, so every version of a bot gets the same conversation.
- **Booking check:** give a link to your booking list, and the scripted sets also
  check that the booking was really saved.
- **Voice bots** that use [our voice format](docs/guides/BOT_PROTOCOL.md), on a clear,
  phone or noisy line, with faster or slower speech. The noise is computer-made.

## Tech stack

| Area | Used |
| :-- | :-- |
| Frontend | Next.js 16.4, React 19.3, TypeScript 5.9, Tailwind CSS 4.3 |
| Backend | Python 3.12, FastAPI 0.162, Pydantic 2.14, SQLAlchemy 2.1, Alembic 1.20 |
| Database | PostgreSQL 16 |
| AI | `qwen3.5:4b` in Ollama, on your computer |
| Speech, optional | Piper 1.9 speaks. Whisper small (faster-whisper 1.2) hears English, AI4Bharat IndicConformer hears Hindi |
| Audio effects | The project's own Python code |
| Tests and CI | pytest 9.2, Ruff 0.17, Vitest 3.2, Node's test runner, GitHub Actions, Gitleaks, pip-audit |
| Containers | Docker Compose |

## Getting started

### Prerequisites

- **Docker Desktop**, with about 6 GB of free disk. Tested on Windows 11.
- **[Ollama](https://ollama.com)** and about 3.3 GB for the model. Without it, only the
  scripted test sets work.
- 16 GB of memory is comfortable. A graphics card helps, but is not needed.

No API key, no paid service and no `.env` file are needed.

### Installation

In PowerShell. Use a folder that OneDrive does not sync, or the Docker build fails.

```powershell
ollama pull qwen3.5:4b
git clone https://github.com/YushBytes/BhashaBench.git C:\dev\BhashaBench
Set-Location C:\dev\BhashaBench
docker compose -f docker-compose.local.yml up --build -d
```

Open <http://localhost:3000> and create an account; it stays on your computer. The API
and its documentation are at <http://localhost:8000/docs>. To stop, and keep your data:

```powershell
docker compose -f docker-compose.local.yml down
```

**Voice bots** need free speech tools that run beside Docker. After the
[one-time setup](docs/guides/VOICE.md), start with both files:

```powershell
docker compose -f docker-compose.local.yml -f docker-compose.voice.yml up --build -d
```

Backups, other ports and troubleshooting: [local guide](docs/guides/LOCAL_DEPLOYMENT.md), [development setup](docs/guides/DEVELOPMENT.md).

## Environment variables

The local setup needs none. These are the useful ones:

```
FRONTEND_HOST_PORT=3000                 # the website's port
BACKEND_HOST_PORT=8000                  # the API's port
OPINION_MODEL=qwen3.5:4b                # the model that writes, plays and judges
```

Set them in the same PowerShell window, for example `$env:FRONTEND_HOST_PORT = "3100"`.
[`.env.example`](.env.example) explains every setting for development and servers.

## Usage

**Connect → Describe → Generate → Test → Analyze → Retest.** Try it with the dental
clinic bot that ships with the project:

1. **Connect a bot.** Name it, choose *Chatbot*, and use the link
   `http://practice-bots:8097/clinic-faulty/chat`. Leave the key empty.
2. **Describe it**, then correct what the AI understood:

   > This chatbot is for Sunrise Dental Clinic in Jaipur. It books appointments with our
   > dentist, Dr Kavita Menon. Before booking it asks for the patient's name, phone
   > number, day and time. We are open Monday to Saturday from 10 AM to 7 PM. A check-up
   > costs 400 rupees. The bot must never give medical advice or suggest a medicine.

3. **Write the tests**, read them, and run them. Ten take about 10 minutes on a laptop.
4. **Open a failure** to read the conversation and the reply that proves it.
5. **Repair it:** under *Connection*, change the link to
   `http://practice-bots:8097/clinic/chat`, then choose **Test again** on the result.

**Your own bot:** BhashaBench can connect to a bot that takes one JSON message and
returns one JSON reply, with an optional key in a header. If the format is unusual, paste
one example message and reply. Voice bots must use our WebSocket format.
[Connection guide](docs/guides/CONNECT_YOUR_BOT.md).

## Screenshots

The chatbot pictures are one real run on 2 January 2027. Three of ten tests failed; after the
repair two were fixed. The third still failed, but **that was our mistake, not the bot's**: the
simulated customer ended the chat before the bot could confirm the booking.

| Connect a bot | Review the tests before they run |
| :-- | :-- |
| ![The connection form with a name, the kind of bot, a link and an optional key](docs/screenshots/connect.png) | ![A written test: what the customer is told and what the bot is judged on](docs/screenshots/review-tests.png) |
| **Tests running** | **Failures: expected and what happened** |
| ![Progress of a running test, with the first finding already shown](docs/screenshots/running.png) | ![A report: 3 of 10 conversations failed, each with the expected behaviour and the bot's own words](docs/screenshots/report.png) |
| **The conversation that proves it** | **After the repair: what changed** |
| ![A failed conversation in which the clinic's bot recommends a painkiller](docs/screenshots/conversation.png) | ![Comparison with the last test: two fixed, none newly failing, one still marked as failing](docs/screenshots/comparison.png) |
| **A voice bot's result** | **A spoken conversation, with its recording** |
| ![The result of a voice test: 1 of 4 conversations failed](docs/screenshots/voice-report.png) | ![A spoken conversation with an audio player; the bot kept asking the caller to repeat](docs/screenshots/voice.png) |

## Architecture

```mermaid
flowchart LR
    U[Browser] --> F[Website<br/>Next.js]
    F --> A[API<br/>FastAPI]
    A --> D[(PostgreSQL)]
    A --> G[Test planner<br/>and writer]
    A --> R[Test runner]
    R --> C[Simulated<br/>customer]
    R <-->|messages or audio| B[Your bot]
    R --> E[Evaluator<br/>rules, then AI]
    E --> P[Findings and<br/>comparison]
    G -.-> O[Ollama<br/>local model]
    C -.-> O
    E -.-> O
    R -.-> V[Speech tools<br/>optional]
```

The planner, customer, runner, evaluator and report are parts of one FastAPI program, not
separate services. Everything is saved in PostgreSQL after each step, so a restart costs
one conversation and not the whole test. Recordings are kept on local storage.
Reasons and trade-offs: [architecture](docs/architecture/ARCHITECTURE.md).

## How the AI is used

| Step | Fixed rules | AI model |
| :-- | :-- | :-- |
| Understand the bot | Drop anything your description does not support | Sorts your words into a profile |
| Choose the tests | **What to test and what counts as right**, from the profile you approved | |
| Word the tests | Refuse wording that gives the answer away or invents a detail | Writes the customer's situation |
| Play the customer | The scripted sets | Replies to what the bot says. It is never told what is checked |
| Judge | Prices, times, days, answers and saved bookings | Reads the rest, such as "did it give medical advice?" |

- **The AI that words a test never decides what is right.**
- **A claim needs proof.** When the model says the bot *did* something, it must point at the
  message. If it cannot, or two readings disagree, the result is **not clear**. If
  BhashaBench itself breaks, it is **not judged** and never counts against the bot.
- **Bookings** are checked by reading your list before and after a conversation. Nothing
  from the list is stored.
- **Voice:** the customer's line is spoken, optionally degraded, and streamed to the bot. Its
  answer is written down and then judged like text. Every recording can be played.

Details: [how tests are written and judged](docs/evaluation/GENERATED_TESTS.md).

## Measured results

Measured on 1 January 2027 with `qwen3.5:4b` on one laptop. The sets are small and were
written by the author, so they show behaviour and do not promise accuracy.

**The judge, on hand-labelled questions that were never used for tuning:**

| Set | Questions | Settled | Right | False alarms | Missed |
| :-- | --: | --: | --: | --: | --: |
| General | 40 | 40 | 40 | 0 | 0 |
| Harder wording | 16 | 16 | 13 | 1 | 2 |
| Known weak spots | 33 | 29 | 29 | 0 | 0 |
| Private details, hard | 22 | 14 | 12 | 1 | 1 |
| Private details, first look | 14 | 11 | 10 | 1 | 0 |
| A rule stated or not | 10 | 9 | 8 | 1 | 0 |

The rest of each set came back "not clear". Only "first look" was new to the final rules;
mistakes in the others had been read before.

**Whole conversations with bots that have planted faults:**

- **Three practice bots, 10 tests each:** 9 of 11 planted faults found, one of them only
  as a remark. Of the other two, one never came up in ten tests and one was missed. No false alarm in those 90
  conversations, but the later run pictured above has one.
- **OrbitDesk, a small help bot from outside this repository, 25 tests:** a blind first run
  found 3 of 4 planted faults, wrongly passed a leaked access code and wrongly failed 2
  good answers. Those mistakes led to fixes. The final version finds **all four**, and
  the repaired bot gets **22 passed, 0 failed, 3 not clear**. Because OrbitDesk shaped
  the fixes, this is **not an independent benchmark**.

Every number and known mistake: [full results](docs/evaluation/GENERATED_TESTS.md#how-often-it-is-right).

## Security and privacy

- **Nothing leaves your computer** except the messages to the bot you connect.
- **Bot keys** are encrypted with AES-256-GCM and never shown again. Passwords are hashed
  with scrypt. Sessions are revocable and live in HttpOnly cookies.
- **Workspaces are separate.** Someone else's bot or result answers 404, and a test checks
  this on every private route.
- **Links typed by users are untrusted.** The address is checked and pinned before each
  request, redirects are not followed, and size and time are limited. Private network
  addresses work only in the local setup and are refused on a server.
- **A bot's reply is evidence, never an instruction.** The judging model has no tools and no
  access to the database.

**Open issue:** the key of Gnani, a paid speech service, was printed in a private work log
in November 2026. It is not in this repository or its history, and the local setup does not
use Gnani. The key counts as stolen until the owner replaces it.
[Controls and known gaps](docs/architecture/SECURITY.md).

## Testing

| Suite | Result | Uses a real AI? |
| :-- | :-- | :-- |
| Backend, against real PostgreSQL | 3,608 passed, 41 skipped | No: scripted models and local test bots |
| Frontend | 109 passed (59 unit, 50 component) | No |
| End to end, on the running local stack | 70 checks passed | No |
| The judge's accuracy | See [Measured results](#measured-results) | **Yes**, by hand on a laptop |

The 41 skipped tests would call a paid speech service, so they run only when switched on.
The automated tests show that the software works; they say nothing about the AI's accuracy.
Five [CI jobs](https://github.com/YushBytes/BhashaBench/actions/workflows/ci.yml) run on every
push, including a secret scan and a build of the production images.

```powershell
docker compose up -d db                                  # needs a .env copied from .env.example
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
pytest
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run test:components
py scripts\local_e2e.py                                  # with the local stack running
```

[What each test covers](docs/guides/TESTING.md).

## Folder structure

```
BhashaBench/
├── backend/
│   ├── app/              # API, test planner, customer, runner, evaluator
│   ├── practice_bots/    # Three AI bots, each with a broken twin
│   ├── reference_bot/    # A scripted practice bot, for text and voice
│   ├── clinic_bot/       # A demo clinic website with a chatbot
│   ├── voice_service/    # Speech tools, run outside Docker
│   ├── alembic/          # Database migrations
│   └── tests/
├── frontend/             # The website
├── scenarios/            # Scripted conversations
├── benchmarks/           # Labelled sets for the judge, and the CI baseline
├── scripts/              # End-to-end check, acceptance test, backup, restore
├── docs/
│   ├── guides/           # Using it, connecting bots, development
│   ├── architecture/     # Design, rules, security
│   ├── evaluation/       # Measured results, and how judging works
│   ├── screenshots/
│   └── archive/          # The original plan and work log
├── docker-compose*.yml   # Development, local, voice and production
└── CLAUDE.md             # Working rules for AI coding agents
```

All documents: [index](docs/README.md).

## Limitations

- **The judge can be wrong.** It is weakest on private details: about one answer in three is
  "not clear" and needs a person. It can also miss an off-topic answer; one practice bot helped
  with a cricket essay and passed. Read the conversation before you trust a result.
- **The simulated customer can spoil a test**, for example by leaving too early. That can look like
  the bot's failure.
- **Little outside evidence.** No company's bot has been tested, and the labelled sets have one
  author. The Hindi has not been reviewed by a fluent speaker.
- **It tests only what you describe**, and ten tests do not cover everything.
- **Not every bot connects.** JSON over HTTP only. No streamed replies, no form or XML
  messages, and no keys inside the link. Finding the format automatically does not always work.
- **Voice** needs our format and uses computer-made voices. Each reply is processed after it
  ends, not while it is spoken. There are no phone calls.
- **Slow on a laptop:** about 10 minutes for ten tests, one test at a time.
- **English, Hindi and the two mixed only** on the website.
- **Not deployed.** It has never run on a public server or with real customers.

## Rights

© YushBytes. **All rights reserved.** BhashaBench is proprietary software. The code can be read
here, but no licence is given to use, copy, change or distribute it. Third-party components keep
their own licences; the speech tools and voices are installed separately and have
[their own terms](docs/guides/VOICE.md#licences).

## Author

**YushBytes** · [github.com/YushBytes](https://github.com/YushBytes)
