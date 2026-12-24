"""A small speech server for this computer: `python -m voice_service --models DIR`.

    GET  /health                       {"status": "ok", "languages": [...], "model": ...}
    POST /speak   {"text", "language", "sample_rate_hz"}      -> audio/wav
    POST /listen?language=en-IN        a 16-bit WAV           -> {"text", "model"}

It runs in its own process and its own environment (docs/VOICE.md), because
Piper is GPL software and both tools are far heavier than the backend. The
backend and the practice bot reach it over HTTP on this machine only.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import threading
import wave
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

VOICES = {"en-IN": "en_US-ljspeech-medium"}
"""No Hindi: Whisper small heard "ग्यारह बजे" as "यारा बजे", so a bot that booked
the wrong time could pass. The measurements are in docs/VOICE.md."""
MODEL = "whisper-small"
MAX_BODY_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 2000

Speak = Callable[[str, str, int], bytes]
Listen = Callable[[bytes, str], str]


def as_said(text: str) -> str:
    """Long numbers digit by digit. Piper reads a phone number as billions."""
    return re.sub(r"\d{5,}", lambda number: " ".join(number[0]), text)


def load(models: Path) -> tuple[Speak, Listen]:
    import numpy as np
    from faster_whisper import WhisperModel
    from piper import PiperVoice, SynthesisConfig

    voices = {
        tag: PiperVoice.load(models / "piper" / f"{name}.onnx") for tag, name in VOICES.items()
    }
    # No sampling noise, so the same words always give the same audio.
    steady = SynthesisConfig(noise_scale=0.0, noise_w_scale=0.0)
    whisper = WhisperModel(
        str(models / MODEL), device="cpu", compute_type="int8", local_files_only=True
    )

    def resample(samples: Any, source: int, target: int) -> Any:
        size = round(len(samples) * target / source)
        spectrum = np.zeros(size // 2 + 1, dtype=complex)
        found = np.fft.rfft(samples)[: len(spectrum)]
        spectrum[: len(found)] = found
        return np.fft.irfft(spectrum, size) * size / len(samples)

    def speak(text: str, language: str, rate: int) -> bytes:
        voice = voices[language]
        chunks = [c.audio_int16_array for c in voice.synthesize(as_said(text), syn_config=steady)]
        if not chunks:
            raise ValueError("there is nothing to say in this text")
        samples = resample(np.concatenate(chunks) / 32768, voice.config.sample_rate, rate)
        out = io.BytesIO()
        with wave.open(out, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return out.getvalue()

    def listen(audio: bytes, language: str) -> str:
        with wave.open(io.BytesIO(audio)) as handle:
            if handle.getsampwidth() != 2:
                raise ValueError("only 16-bit WAV is accepted")
            rate, channels = handle.getframerate(), handle.getnchannels()
            frames = np.frombuffer(handle.readframes(handle.getnframes()), "<i2")
        if len(frames) == 0:
            return ""
        samples = frames.reshape(-1, channels).mean(axis=1) / 32768
        segments, _ = whisper.transcribe(
            resample(samples, rate, 16_000).astype(np.float32),
            language=language.split("-")[0],
            beam_size=5,
            condition_on_previous_text=False,
        )
        # Its own estimate that a stretch holds no speech; it invents words there.
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.9)

    return speak, listen


def build_server(address: tuple[str, int], speak: Speak, listen: Listen) -> ThreadingHTTPServer:
    one_at_a_time = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, document: dict[str, Any]) -> None:
            self._send(status, json.dumps(document, ensure_ascii=False).encode())

        def do_GET(self) -> None:
            if self.path != "/health":
                return self._json(404, {"error": "not found"})
            self._json(200, {"status": "ok", "languages": sorted(VOICES), "model": MODEL})

        def do_POST(self) -> None:
            length = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"\d{1,9}", length) or int(length) > MAX_BODY_BYTES:
                self.close_connection = True
                return self._json(413, {"error": "the request has no usable size"})
            body = self.rfile.read(int(length))
            where = urlsplit(self.path)
            try:
                if where.path == "/speak":
                    asked = json.loads(body)
                    text, language = str(asked["text"]).strip(), str(asked["language"])
                    rate = int(asked.get("sample_rate_hz", 16_000))
                    if not 8_000 <= rate <= 48_000 or not 0 < len(text) <= MAX_TEXT_CHARS:
                        raise ValueError("the text or the sample rate is out of range")
                    self._known(language)
                    with one_at_a_time:
                        audio = speak(text, language, rate)
                    return self._send(200, audio, "audio/wav")
                if where.path == "/listen":
                    language = parse_qs(where.query).get("language", [""])[0]
                    self._known(language)
                    with one_at_a_time:
                        heard = listen(body, language)
                    return self._json(200, {"text": heard, "model": MODEL})
            except (ValueError, KeyError, TypeError, EOFError, wave.Error) as exc:
                return self._json(422, {"error": f"{type(exc).__name__}: {exc}"[:200]})
            self._json(404, {"error": "not found"})

        @staticmethod
        def _known(language: str) -> None:
            if language not in VOICES:
                raise ValueError(f"only {', '.join(sorted(VOICES))} are available")

        def log_message(self, format: str, *args: Any) -> None:
            """Quiet: a request line says nothing, and its body is a conversation."""

    return ThreadingHTTPServer(address, Handler)


def main() -> int:
    parser = argparse.ArgumentParser(prog="voice_service")
    parser.add_argument("--models", type=Path, required=True, help="folder with piper/ and whisper")
    parser.add_argument("--port", type=int, default=8096)
    args = parser.parse_args()
    print("Loading the voices and the listening model...", flush=True)
    # Loopback only. Docker Desktop still reaches it as host.docker.internal.
    server = build_server(("127.0.0.1", args.port), *load(args.models))
    print(f"Ready on http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    return 0
