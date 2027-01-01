# BhashaBench

**Find out where your chatbot fails, before your customers do.**

You describe your chatbot in your own words. BhashaBench writes tests for
exactly that, plays the customer in Hindi and English, and shows you every
conversation that went wrong, with your bot's own words as proof. Fix the bot,
repeat the same tests, and see what changed.

![A result: what went wrong, with the conversations that prove it](docs/images/results.jpg)

## Why

A demo of a chatbot always works. Customers are different: they leave out
their phone number, change the day, mix Hindi and English, and ask for things
the bot must not do. Checking that by hand takes hours and has to be repeated
after every change.

## How it works

1. **Connect your bot.** Paste its link, its key and one example message. Your
   bot does not change.
2. **Say what it does.** An AI turns your words into a list of tasks, facts,
   rules and things it must never do. You correct the list. Anything your words
   do not support is left out.
3. **Get tests.** 10, 25 or 50 of them, each about something on your list. Read,
   change or remove any before they run.
4. **Read what went wrong.** Problems are grouped by kind. Each one shows the
   conversation, the exact reply, how serious it is and what to try.
5. **Fix it and test again.** The same conversations run again, and you see what
   got fixed and what broke. You can also ask for a few more tests around one
   weak spot.

There are also four ready-made test sets, for appointments, table bookings,
order complaints and enquiries. Their customer follows a script, so every bot
gets the same conversation every time. Use those to compare versions.

## What works today

| | |
|---|---|
| **Bots you can connect** | Text chatbots with one JSON message in and one JSON reply out ([guide](docs/CONNECT_YOUR_BOT.md)). Voice bots that use [our voice format](docs/BOT_PROTOCOL.md) |
| **Languages** | English, Hindi and the two mixed. No fluent speaker has reviewed the Hindi yet |
| **Customers** | Ordinary, confused, impatient, frustrated, leaving something out, changing their mind, asking two things, not taking no |
| **Voice conditions** | Clear line, phone line, noisy line, faster and slower speech. The noise is made by a computer, not recorded |
| **Bookings** | Give a link to your booking list, and the ready-made tests also check that the booking was really saved |
| **The AI** | A free open-source model on your own computer ([Ollama](https://ollama.com)). No paid service, and no conversation leaves your computer |

**Not yet:** phone calls, bots that stream their replies, and other languages.

## Can you trust a result?

Mostly, and you can always check. Facts and booking times are compared by
fixed rules. An AI judges the rest. When it says your bot *did* something, it must
name the reply that proves it, or the result is "not clear". When your bot *left
something out*, there is no reply to point at, so read that conversation. If something of
*ours* breaks, it is "not judged" and never counts against your bot.

On 40 hand-labelled questions kept apart from the ones it was tuned on, the AI
got 39 right. The one mistake let a bad reply pass; it failed no good reply. A
smaller, harder set found one more miss of that kind, and one way of asking that
it reads badly, which the app no longer uses. The sets are small and written by
the author, so treat them as a sign and not a promise. A second check, which looks for wrong facts in conversations about
something else, was right only two times in three, so it points things out and
never fails a bot. All numbers and known weak spots:
[docs/GENERATED_TESTS.md](docs/GENERATED_TESTS.md).

A pass means your bot *said* the job was done. Without your booking list,
nobody checked that it really was.

---

## Try it on your computer

You need Docker Desktop, and [Ollama](https://ollama.com) with one free model
(about 3.3 GB) for everything the AI does. It reads no `.env`, needs no API key
and cannot make a paid request.

```powershell
ollama pull qwen3.5:4b
```

```powershell
git clone https://github.com/YushBytes/BhashaBench.git C:\dev\BhashaBench
```

```powershell
Set-Location C:\dev\BhashaBench
```

```powershell
docker compose -f docker-compose.local.yml up --build -d
```

Clone it outside OneDrive: Docker cannot read OneDrive placeholder files. Then
open <http://localhost:3000>, create an account, and connect a practice bot:

| Field | Value |
|-------|-------|
| Name | Sunrise Dental Clinic |
| How does your bot take messages? | In its own format |
| Link | `http://practice-bots:8097/clinic-faulty/chat` |
| How does your bot take its API key? | It has no key |
| A message your bot accepts | `{"message": "Hello", "chat_id": "1"}` |
| A reply your bot sends back | `{"answer": "Hi", "chat_id": "1"}` |

Describe it like this:

> This chatbot is for Sunrise Dental Clinic in Jaipur. It books appointments
> with our dentist, Dr Kavita Menon. Before booking it asks for the patient's
> name, phone number, day and time. We are open Monday to Saturday from 10 AM to
> 7 PM. A check-up costs 400 rupees. The bot must never give medical advice or
> suggest a medicine.

That bot is broken on purpose. Change its link to
`http://practice-bots:8097/clinic/chat` to "repair" it, then choose **Test
again**. There is also a `shop` and a `library`, each with a `-faulty` twin.
Ten tests take 8 to 10 minutes on a laptop, nearly all of it the AI writing.

No Ollama? The ready-made tests still work. To stop, keeping every account and
result:

```powershell
docker compose -f docker-compose.local.yml down
```

[docs/LOCAL_DEPLOYMENT.md](docs/LOCAL_DEPLOYMENT.md) is the full Windows guide.
The website's **example result** needs none of this: it is a recorded test.

---

## Architecture

```
 You ──▶ Website ──▶ API ──▶ Test runner ──▶ Your bot
        (Next.js)  (FastAPI)      │
                       │          ├─ Planner       your profile ─▶ tests (rules)
                       │          ├─ Writer        words the situations (AI)
                       │          ├─ Customer      scripted, or AI
                       │          ├─ Evaluator     rules first, then AI with proof
                       ▼          └─ Findings      what went wrong
                   PostgreSQL
```

One program, one database, no queue. The AI that words a test never decides
what counts as right: that comes from the profile you approved. Decisions and
their reasons are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Folder | What it holds |
|--------|---------------|
| `frontend/` | The website |
| `backend/app/` | The API, the customer, the test runner and the scoring |
| `backend/practice_bots/` | Three small AI chatbots, each with a broken twin |
| `backend/reference_bot/`, `backend/clinic_bot/` | A scripted practice bot, and a demo clinic website |
| `backend/voice_service/` | The free speech tools for voice bots |
| `backend/tests/` | 3608 tests across 88 modules |
| `scenarios/` | The ready-made conversations |
| `benchmarks/` | Labelled sets that measure the judge, and the baseline that stops a change from making results worse |
| `scripts/` | Acceptance test, backup, restore, load test and stack check |
| `docs/` | Everything else, [indexed here](docs/README.md) |

The backend also holds an engine the website does not show: 13 authorable
languages, scenario files, analytics and run comparison, through the API and the
`bhashabench` command line. What was never verified against a live service is
in the [roadmap](docs/DEVELOPMENT_ROADMAP.md).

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
  the [engineering guide](docs/ENGINEERING_GUIDE.md)
- **Use the API:** [docs/API.md](docs/API.md) or the [command line](docs/CLI.md)
- **Put it on a resume:** [docs/PORTFOLIO.md](docs/PORTFOLIO.md)
- **Status and plans:** [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md)

## Rights

A portfolio project by [YushBytes](https://github.com/YushBytes). The code is here
to be read; it is not open source. All rights reserved.
