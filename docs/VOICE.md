# Testing a voice bot

BhashaBench can talk to a voice bot out loud, for free, in **English**, and in
**Hindi** if you add two more files.
Open-source programs do the speaking and listening on your own computer:
[Piper](https://github.com/OHF-Voice/piper1-gpl) speaks the caller's lines and
[Whisper](https://github.com/SYSTRAN/faster-whisper) writes down what the bot
says. In Hindi, AI4Bharat's IndicConformer listens instead of Whisper. Nothing
is sent to a paid service.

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

### Add Hindi (optional, about 200 MB)

| Folder | Files | From |
|--------|-------|------|
| `piper\` | `hi_IN-rohan-medium.onnx`, `hi_IN-rohan-medium.onnx.json` | [piper-voices](https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/rohan/medium) |
| `indicconformer-hi\` | `model.int8.onnx`, `config.json`, `vocab.txt` | [ai4bharat-indicconformer-hi-onnx](https://huggingface.co/OpenVoiceOS-Model-Exports/ai4bharat-indicconformer-hi-onnx/tree/main) |

Read [Licences](#licences) first: the Hindi voice is for your own use only.
Without these files a Hindi voice test is refused with a clear message.

## Use it

Start the speech tools and leave the window open:

```powershell
Set-Location C:\dev\BhashaBench\backend; C:\dev\bhashabench-voice\venv\Scripts\python.exe -m voice_service --models C:\dev\bhashabench-voice\models
```

When it says `Ready` and lists the languages it has, start the site with voice switched on:

```powershell
docker compose -f docker-compose.local.yml -f docker-compose.voice.yml up --build -d
```

Choose **Connect a bot**, then **By voice**. To try it with the practice bot,
use the link `ws://reference-bot:8090/v1/voice` and the key
`bhashabench-local-reference-bot`.

A test takes about three minutes for each language, because the four
conversations happen in real time.

### Test on a bad line

On the bot's page, choose how the call sounds:

| Choice | What changes |
|--------|--------------|
| Clear line | Nothing |
| Phone line | Only the sounds a telephone carries |
| Noisy line | Steady noise over the caller. Made by a computer, not recorded |
| Faster or slower speech | How fast the caller speaks |

Only what the bot hears changes. Run the clear line first: a conversation that
passes there and fails on a bad line shows what the line did.

## How far to trust a result

The scoring is the same as for a text bot, but it works from **what we
heard**. Each conversation can be played on its page. If a failed one has a
strange word in it, listen before you change the bot.

Measured on one laptop, 2026-12-24, with Piper speaking:

| | Result |
|---|---|
| English times and numbers | 5 of 5 sentences heard exactly |
| Hindi clock times: every hour, half and quarter hours, opening hours | 45 of 45 right |
| Hindi phone numbers, digit by digit | 3 of 3 right |
| Whisper small on 19 of the same Hindi times | 3 written cleanly, which is why it is not used for Hindi |
| 35 typical Hindi bot replies, typed against spoken | Every time read the same. The scorer read 29 the same way in full; the spellings and questions behind the other differences were then added to the rules |
| The practice bot by voice, all four kinds of job | 13 of 16 passed in Hindi and 13 of 16 in English; the other three are flaws it has on purpose, the same ones the typed tests find |

The Hindi model writes "दस बजे", not "10 बजे", and no punctuation. Fixed rules
turn its words into digits, sentences and questions before anything is scored
(`backend/voice_service/hindi.py`).

The practice bot on each kind of line, 2026-12-31, 4 conversations each. It
fails the unclear request on purpose, so 3 of 4 is its best:

| Line | English | Hindi |
|------|---------|-------|
| Clear | 3 passed | 3 passed |
| Phone line | 3 passed | 2 passed |
| Noisy line | 2 passed | 2 passed |
| Faster speech | 2 passed | 3 passed |
| Slower speech | 3 passed | 2 passed |

Four of the five extra failures came when the caller gave a phone number, and
one when the caller asked for the booking. The same words worked on the clear
line, so the practice bot most likely misheard them. Each line was tried once, so this shows that the
choices work, not how much harder each line is.

Other limits:

- These results come from one clear Hindi voice made by a computer. Real people,
  accents, other voices and background noise are not measured.
- The Hindi model sometimes drops the last sound of a very short reply.
- Numbers said in English inside a Hindi sentence ("नाइन एट") are not turned into
  digits.
- The English caller has a US accent and says "Rahul Sharma" as "ruffle
  sharmer", so in spoken English tests the caller is David Thomas.
- The conversation that mixes Hindi and English is left out, because neither
  voice can say it: four conversations instead of five.
- Numbers of five or more digits are said digit by digit.
- Reply times are measured from the end of the caller's sentence to the
  bot's first sound.

## Licences

Whisper, faster-whisper, IndicConformer and onnx-asr are MIT. The `ljspeech`
voice is public domain.
The Hindi `rohan` voice is not open: IIT Madras allows copies for use inside
your own organisation and forbids passing it on. So this repository does not
contain it, and it must not be put on a public server without their permission.
Piper is GPL-3.0, so it is not part of this repository or its Docker images:
`voice_service` runs as its own program and you install Piper yourself.
