# Testing a voice bot

BhashaBench can talk to a voice bot out loud, for free, in **English only**.
Two open-source programs do the speaking and listening on your own computer:
[Piper](https://github.com/OHF-Voice/piper1-gpl) speaks the caller's lines and
[Whisper](https://github.com/SYSTRAN/faster-whisper) writes down what the bot
says. Nothing is sent to a paid service.

The bot must speak the
[BhashaBench voice format](BOT_PROTOCOL.md#bhashabench-voice-bot1--streaming-voice-phase-9)
(a WebSocket). Phone calls are not supported.

## Set it up on Windows

You need Python 3.10 or newer and about 1 GB of free space. The voice and the
listening model are about 550 MB of that.

```powershell
py -m venv C:\dev\bhashabench-voice\venv
C:\dev\bhashabench-voice\venv\Scripts\python.exe -m pip install -r C:\dev\BhashaBench\backend\voice_service\requirements.txt
```

Download these files into `C:\dev\bhashabench-voice\models`:

| Folder | Files | From |
|--------|-------|------|
| `piper\` | `en_US-ljspeech-medium.onnx`, `en_US-ljspeech-medium.onnx.json` | [piper-voices](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/ljspeech/medium) |
| `whisper-small\` | `model.bin`, `config.json`, `tokenizer.json`, `vocabulary.txt` | [faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small/tree/main) |

## Use it

Start the speech tools and leave the window open:

```powershell
Set-Location C:\dev\BhashaBench\backend; C:\dev\bhashabench-voice\venv\Scripts\python.exe -m voice_service --models C:\dev\bhashabench-voice\models
```

When it says `Ready`, start the site with voice switched on:

```powershell
docker compose -f docker-compose.local.yml -f docker-compose.voice.yml up --build -d
```

Choose **Connect a bot**, then **By voice**. To try it with the practice bot,
use the link `ws://reference-bot:8090/v1/voice` and the key
`bhashabench-local-reference-bot`.

A conversation takes a few minutes, because it happens in real time and a
laptop needs several seconds to listen to each reply.

## How far to trust a result

The scoring is the same as for a text bot, but it works from **what we
heard**. Each conversation can be played on its page. If a failed one has a
strange word in it, listen before you change the bot.

Measured on one laptop with Whisper small, 2026-12-24, with Piper speaking:

| | Result |
|---|---|
| English times and numbers | 5 of 5 sentences heard exactly |
| The practice bot, tested by voice (appointments) | 3 of 4 passed; the fourth is the flaw it has on purpose |
| Hindi clock times | 2 of 3 misheard: "11 बजे" came back as "यारा बजे", "रात 9 बजे" as "रात्नो बजे" |

That is why Hindi is refused. A bot that booked the wrong time in Hindi could
have passed. Hindi needs a better listening model first.

Other limits:

- The caller has one clear voice with a US accent, on a quiet line. Indian
  accents and background noise are not tested.
- That voice says "Rahul Sharma" as "ruffle sharmer", so in spoken tests the
  caller is David Thomas, and the conversation that mixes Hindi and English is
  left out: four conversations instead of five. How well a bot hears Indian
  names is not tested.
- Numbers of five or more digits are said digit by digit.
- Reply times are measured from the end of the caller's sentence to the
  bot's first sound.

## Licences

Whisper and faster-whisper are MIT. The `ljspeech` voice is public domain.
Piper is GPL-3.0, so it is not part of this repository or its Docker images:
`voice_service` runs as its own program and you install Piper yourself.
