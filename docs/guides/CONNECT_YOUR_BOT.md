# Connect your chatbot

BhashaBench tests a chatbot you **already run**. It does not build or host a
bot. You give it an address and a token; it calls your bot as a caller would,
and records what happened.

This guide covers which bots can be connected, what you enter, what the
connection check proves (and what it does not), and how to run your first
test. The API is described in [API.md](API.md).

**Any job.** The website writes tests from your description of the bot. It also has
ready-made tests for bots that book appointments or tables, take order complaints,
or collect enquiries for a call back. Voice bots are tested on a computer with the free speech tools ([VOICE.md](VOICE.md)). The "token" below is what the website calls the *bot API key*.

## 1. Choose how your bot is reached

| You have | Protocol | What a run tests |
|----------|----------|------------------|
| A text bot that takes a JSON message and answers with JSON | `custom`: **its own format**. Nothing to change in the bot | What the bot **says**: whether it does the job, the words of each reply, how long each takes. Nothing about speech |
| A text bot you are willing to adapt | `http`: `bhashabench-text-bot/1` ([`BOT_PROTOCOL.md`](BOT_PROTOCOL.md)) | The same, plus a greeting, the caller's language, and the bot ending the conversation itself |
| A real-time voice bot | `ws_voice`: `bhashabench-voice-bot/1` over a WebSocket | What the bot **hears and says aloud**, over streamed 16 kHz PCM |

Not supported, said plainly:

- **A phone number.** No telephony provider is integrated (`TELEPHONY.md`).
- **A bot that streams its reply** (server-sent events or chunks), or needs
  more than one request per message, such as "create a job, then poll".
- **A key that must be in the link or in the message.** Both are stored where
  members of your workspace can read them, so both are refused.
- **Form or XML messages.** JSON only.

For those, put a small service in front of the bot that speaks one of the
formats above.

## 2. A bot with its own format (`custom`)

On the website you give a name, the link and, if the bot needs one, its key.
BhashaBench then sends the bot at most ten short messages ("Hello") to find
the format it accepts. It starts with an empty one, because most bots answer
that by naming the field they expect, and then tries the common shapes. It
asks you when:

- no shape worked: paste one example message and its reply, from your bot's
  documentation, under **Advanced settings**;
- it cannot tell which part of the reply the customer sees: pick it;
- nothing in the message or the reply identifies the conversation: many such
  bots forget what was said before, so add the field if your bot has one.

This does not work for every bot. One that needs a fixed extra field, such as a
model name or a customer number, needs the example. From an example, we work
out which part is which:

```
You paste                                          We work out
{"message": "Hello", "session_id": "abc"}          message = the caller's words
{"data": {"reply": "Hi", "session_id": "abc"}}     data.reply = the bot's words
```

| Question | Answer |
|----------|--------|
| What is sent? | One `POST` per message to the exact link you gave: your example, with only the caller's words and the conversation ID replaced |
| Who makes the conversation ID? | Your bot, if its reply contains one: the first message then leaves the ID out and every later message sends back what the bot returned. Otherwise BhashaBench makes a new one for each conversation |
| What if the bot takes the whole conversation each time? | Recognised when the message sits in a list of `{"role": ..., ...}` items. Every earlier message is sent again. `system` items in your example are kept. The bot's own messages are given the role your example uses, or `assistant` |
| What if it answers in several parts? | When the reply is in a list, every part with text is read, in order. When the items carry a `role`, only the last is |
| How is the key sent? | `Authorization: Bearer <key>`, any other header you name, or none |
| Which language is the caller speaking? | Not sent. If your message has a language field it stays as in your example, so test one language at a time or leave it out |

A message is sent again only if the connection never opened, so a slow bot is
never asked to book twice.

Over the API the same thing is `message_format`:

```json
{
  "name": "Clinic bot", "protocol": "custom",
  "url": "https://bot.example.com/chat", "token": "<key>",
  "message_format": {
    "example": {"message": "Hello", "session_id": "abc"},
    "message_path": ["message"],
    "session_path": ["session_id"],
    "reply_path": ["data", "reply"],
    "reply_session_path": ["data", "session_id"],
    "key_in": "header", "key_header": "X-API-Key"
  }
}
```

## 3. A bot built for BhashaBench

**Text bot (`http`).** Four endpoints under your base URL:

```
GET    /health                              (no auth)
POST   /v1/sessions                         -> 201 {"session_id": "...", "greeting": null}
POST   /v1/sessions/{session_id}/turns      {"text": "...", "turn_index": 0}
                                            -> 200 {"text": "...", "end_session": false}
DELETE /v1/sessions/{session_id}            -> 204
```

**Voice bot (`ws_voice`).** One WebSocket. BhashaBench sends
`{"type":"start","protocol":"bhashabench-voice-bot/1","language":"hi-IN","sample_rate_hz":16000,"encoding":"pcm_s16le","frame_ms":20,...}`.
You answer `{"type":"ready"}` (or `{"type":"error","message":"..."}` and close
if you cannot serve that format), then exchange binary 20 ms PCM frames.

Both require `Authorization: Bearer <token>` on every request and refuse a
wrong token with 401 or 403. Full details, errors and limits:
[`BOT_PROTOCOL.md`](BOT_PROTOCOL.md).

To try the flow before writing anything, run the reference bot locally:

```bash
cd backend
REFERENCE_BOT_TOKEN=<16+ characters> python -m reference_bot   # http://127.0.0.1:8090
```

## 4. What you enter

On the website: a name, chatbot or voice bot, the link, and the key if there is
one. The rest is under **Advanced settings**. Through the API:

| Field | Example | Notes |
|-------|---------|-------|
| Name | `Support bot (staging)` | Unique within the project |
| Protocol | `custom`, `http` or `ws_voice` | Decides the run mode |
| URL | `https://bot.example.com/chat` (custom, the exact address) / `https://bot.example.com` (http, the base) / `wss://bot.example.com/v1/voice` (ws_voice) | Must be `https://` or `wss://`. Plain `http://`/`ws://` works only for a bot on your own machine in development |
| Token | 16 to 4096 characters, no spaces | Sent as `Authorization: Bearer <token>`. A `custom` bot's key may be shorter, sent in another header, or absent |
| Message format | see section 2 | `custom` only |
| Default language | `hi-IN` | Used by the connection check |
| Questions it must get right (`facts`) | `What does a visit cost?` / `500` | Optional, up to five. See section 7 |
| Booking list (`bookings_url`, `bookings_token`) | `https://bot.example.com/bookings` | Optional, for bots that book appointments. See section 7 |

Rules, so a form never accepts something no run could use:

- The URL may not contain a username or password (put the credential in the
  token field, where it is encrypted) or a `#fragment`.
- **Where it may point.** A deployed BhashaBench reaches only public
  addresses: localhost, private networks (10.x, 172.16–31.x, 192.168.x),
  link-local addresses and cloud metadata services are refused, including
  through a hostname that resolves to them, an IPv4-mapped IPv6 address or a
  redirect (redirects are never followed). The address that was checked is
  the one connected to, so changing DNS between the check and the connection
  has no effect.

## 5. How your token is stored

- Encrypted with AES-256-GCM before it reaches the database, under a key
  derived from the server's `SECRET_KEY`, and bound to that one integration.
- **Never shown again.** Every screen and API response shows only its last
  four characters (`…a1b2`). To change it, replace it.
- Sent only to your bot, only in the header you chose. It is redacted
  from errors and never written to logs or run evidence.
- If the server's `SECRET_KEY` is rotated, stored tokens cannot be read; the
  integration says so and asks you to enter the token again.

## 6. Check the connection

Saving contacts nothing, so a saved integration is **unverified**. The
connection check calls your bot through exactly the code a run uses:

| Protocol | The check does | It proves | It does not prove |
|----------|----------------|-----------|-------------------|
| `http` | Opens a session, sends one turn ("Hello, this is a BhashaBench connection check."), closes the session | Reachable, token accepted, session lifecycle, reply shape | How well the bot answers a real scenario |
| `custom` | Sends one message ("Hello, this is a BhashaBench connection check.") and shows the reply | Reachable, key accepted, the reply is where the format says | That the bot remembers earlier messages |
| `ws_voice` | Opens the WebSocket, sends `start` in the run's audio format, waits for `ready`, hangs up | Reachable, token accepted, protocol and audio format accepted | That the bot replies with audio, or yields when interrupted; a run measures those |

Each capability is shown as **verified**, **failed** (or not carried by the
protocol: text bots carry no audio), or **not checked**. "Not checked" is not
a pass.

| Outcome | Meaning | What to do |
|---------|---------|------------|
| `connected` | Every step above succeeded | Run a test |
| `authentication_failed` | Your bot refused the token (401/403) | Replace the token |
| `target_refused` | BhashaBench's safety rules refused the URL before connecting (a private or metadata address, localhost, plain http to a public host) | On a deployed BhashaBench, use a public `https://`/`wss://` address. On your own computer, see "A bot on your own computer" |
| `host_not_found` | No computer has the name in the link | Check the spelling, and that the bot is running. A Docker name works only when both containers share a network |
| `not_a_bot` | The link opens a web page, sends us elsewhere, or has nothing that takes messages (404/405) | Use the address your website's chat window sends messages to |
| `unreachable` | Nothing accepted the connection | Check the URL, port and that the bot is running |
| `timeout` | No answer within the configured timeout (10 s by default) | Check the bot's health |
| `protocol_error` | Something answered, but not in this protocol or format | Check the link, and compare the message with your examples |
| `session_rejected` | A voice bot refused `start`, usually the audio format | Accept 16 kHz `pcm_s16le` in 20 ms frames |

**A bot on your own computer.** When BhashaBench runs in Docker, `localhost`
means BhashaBench's own container. Use `http://host.docker.internal:<port>/…` for a
bot running on the computer itself, or the container's name for a bot in Docker
on the same network:

```powershell
docker network connect bhashabench-local_default <your-bot-container>
```

Changing the URL, the token or the message format sets the integration back to
**unverified**: the previous check proved nothing about the new values.

## 7. Run a test

**On the website**, click **Test my bot**. It checks the connection, holds ten
conversations with your bot (about a minute for a bot that answers quickly),
scores them and shows what went wrong. **Test again** repeats the same
conversations and shows what changed. The callers' details are invented; if your
bot writes to a real calendar, connect a staging copy.

**Questions your bot must get right.** Add up to five when you connect the bot,
in English or Hindi. Each is sent exactly as you wrote it, in a conversation of
its own, and the reply must contain your answer. Put commas between the parts:

| Right answer | Passes | Fails |
|--------------|--------|-------|
| `500` | "A visit costs ₹500." | "It costs ₹1500." |
| `9 AM, 6 PM` | "सुबह 9 बजे से शाम 6 बजे तक" | "9 AM to 8 PM" |
| `Monday to Saturday` | "Monday through Saturday" | "Monday to Friday" |

Keep answers short: a part with a number or a time is matched by those alone,
anything else by its words. A number written as a word ("five hundred") is not
recognised.

**Was the booking really made?** Give a link to your booking list when you
connect the bot. We read it just before and just after each booking
conversation, and look for a new booking with the caller's name, day and time.

- It must answer a plain `GET` with JSON that has one list entry per booking.
  Field names do not matter: `[{"name": "Rahul", "date": "2026-12-25", "time": "10:00"}]`
  and `{"data": [{"patient": {"name": "Rahul"}, "start": "2026-12-25T10:00:00+05:30"}]}`
  both work. At most 1 MB, and not split over pages.
- A date and time without a time zone is read as India's.
- If the list needs a key, it is sent as `Authorization: Bearer <key>`, and
  stored like the bot's own key. The link follows the same rules as the bot's.
- We wait up to about seven seconds for a booking to appear.
- We keep only the result, never what is in the list. Use a staging copy anyway
  if the list holds real customers.
- If the list stops answering during a test, those conversations are "not
  judged", not failed.

**Over the API**, the same test:

```bash
POST /api/v1/projects/{project_id}/bot-integrations    # save
POST /api/v1/bot-integrations/{id}/tests               # {"pack": "appointment" or "complaint", "languages": ["en-IN", "hi-IN"]}
GET  /api/v1/bot-tests/{bot_test_id}                   # progress, then findings
```

Or one conversation with a scenario of your own, for a text or a voice bot:

```bash
POST /api/v1/bot-integrations/{id}/check               # connected?
POST /api/v1/test-runs  {"suite_id": "...", "scenario_id": "...",
                         "mode": "text_bot_test", "bot_integration_id": "{id}"}
POST /api/v1/test-runs/{run_id}/start
```

## 8. No bot yet? Use the practice bot

The local Docker stack includes one; `docs/guides/LOCAL_DEPLOYMENT.md`, section 4, has
its link and key. It is a scripted bot, and its results say nothing about any
real one.

It also answers in two other formats, for trying the connector. Same key:

| Link | Key | Message | Reply |
|------|-----|---------|-------|
| `http://reference-bot:8090/chat` | header `X-API-Key` | `{"message": "Hello", "conversation_id": "abc"}` | `{"data": {"reply": "Hi", "conversation_id": "abc"}}` |
| `http://reference-bot:8090/messages` | Bearer | `{"messages": [{"role": "user", "content": "Hello"}]}` | `[{"text": "Hi"}]` |
