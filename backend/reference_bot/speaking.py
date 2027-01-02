"""The practice bot's real voice: `bhashabench-voice-bot/1`, listening and speaking.

It answers from the same script as the text endpoints, so it has the same
deliberate flaws. Its ears and mouth are `voice_service` (docs/guides/VOICE.md).
"""

from __future__ import annotations

import asyncio
import hmac
import io
import json
import logging
import re
import wave

import httpx2
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from reference_bot.responder import Script
from reference_bot.voice import FRAME_MS, SAMPLE_RATE, VOICE_PROTOCOL

FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2
MAX_TURN_BYTES = SAMPLE_RATE * 2 * 60
logger = logging.getLogger("reference_bot.speaking")


def _wav(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm)
    return out.getvalue()


def as_typed(heard: str) -> str:
    """The script was written for typed text; Whisper writes "8 p.m. Is that correct?"."""
    heard = heard.replace("p.m.", "PM").replace("a.m.", "AM")
    return re.sub(r"[.,]? is that correct", " - is that correct", heard, flags=re.IGNORECASE)


async def _answer(client: httpx2.AsyncClient, script: Script, pcm: bytes, language: str) -> bytes:
    """What the bot says to what it heard, as 16 kHz PCM."""
    heard = await client.post("/listen", params={"language": language}, content=_wav(pcm))
    heard.raise_for_status()
    said = await client.post(
        "/speak",
        json={
            "text": script.respond(as_typed(heard.json()["text"])).text,
            "language": language,
            "sample_rate_hz": SAMPLE_RATE,
        },
    )
    said.raise_for_status()
    with wave.open(io.BytesIO(said.content)) as handle:
        return handle.readframes(handle.getnframes())


def register_speaking_voice(app: FastAPI, *, token: str, script: Script, service_url: str) -> None:
    expected = f"Bearer {token}".encode()

    @app.websocket("/v1/voice")
    async def voice(socket: WebSocket) -> None:
        if not hmac.compare_digest(socket.headers.get("authorization", "").encode(), expected):
            await socket.close(code=1008, reason="unauthorized")
            return
        await socket.accept()
        pcm, turn = bytearray(), 0
        try:
            start = await socket.receive_json()
            if (
                start.get("protocol") != VOICE_PROTOCOL
                or start.get("sample_rate_hz") != SAMPLE_RATE
            ):
                await socket.send_json({"type": "error", "message": "16 kHz pcm_s16le only"})
                await socket.close(code=1002)
                return
            language = str(start.get("language", ""))
            await socket.send_json({"type": "ready", "protocol": VOICE_PROTOCOL})
            async with httpx2.AsyncClient(
                base_url=service_url, timeout=120.0, trust_env=False
            ) as client:
                while True:
                    message = await socket.receive()
                    if message.get("type") == "websocket.disconnect":
                        return
                    if (frame := message.get("bytes")) is not None:
                        if len(pcm) < MAX_TURN_BYTES:
                            pcm += frame
                        continue
                    control = json.loads(message.get("text") or "{}")
                    if control.get("type") == "hangup":
                        return
                    if control.get("type") != "caller_turn_end":
                        continue
                    reply = await _answer(client, script, bytes(pcm), language)
                    pcm.clear()
                    for at in range(0, len(reply), FRAME_BYTES):
                        await socket.send_bytes(reply[at : at + FRAME_BYTES])
                        await asyncio.sleep(FRAME_MS / 1000)
                    await socket.send_json({"type": "turn_end", "turn_index": turn})
                    turn += 1
        except WebSocketDisconnect:
            return
        except (httpx2.HTTPError, KeyError, ValueError) as exc:
            logger.warning("the practice bot lost its voice: %s", type(exc).__name__)
            await socket.close(code=1011)


__all__ = ["register_speaking_voice"]
