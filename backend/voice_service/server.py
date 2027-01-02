"""A small speech server for this computer: `python -m voice_service --models DIR`.

    GET  /health                       {"status": "ok", "languages": [...], "models": {...}}
    POST /speak   {"text", "language", "sample_rate_hz", "speed"} -> audio/wav
    POST /listen?language=en-IN        a 16-bit WAV           -> {"text", "model"}

It runs in its own process and its own environment (docs/guides/VOICE.md), because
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
from collections.abc import Callable, Iterable, Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from voice_service.hindi import as_written

VOICES = {"en-IN": "en_US-ljspeech-medium", "hi-IN": "hi_IN-rohan-medium"}
MODELS = {"en-IN": "whisper-small", "hi-IN": "indicconformer-hi"}
"""Hindi has its own listener: Whisper small heard "ग्यारह बजे" as "यारा बजे", so a
bot that booked the wrong time could pass. The measurements are in docs/guides/VOICE.md."""
SENTENCE_PAUSE_SECONDS = 0.4
"""Quiet this long ends a sentence. Within one, the longest measured was 0.32 s."""
MAX_BODY_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 2000

Speak = Callable[[str, str, int, float], bytes]
Listen = Callable[[bytes, str], str]


def as_said(text: str) -> str:
    """Long numbers digit by digit. Piper reads a phone number as billions."""
    return re.sub(r"\d{5,}", lambda number: " ".join(number[0]), text)


def broken_at(tokens: Sequence[str], times: Sequence[float], pauses: Iterable[float]) -> str:
    """The heard text with a new line where the speaker paused.

    The model may place a sound slightly off, so a pause breaks the text at the
    widest gap around it, and only between words.
    """
    starts = [i for i in range(1, len(tokens)) if tokens[i].startswith(" ")]
    breaks = set()
    for pause in pauses:
        near = [i for i in starts if times[i - 1] - 0.3 <= pause <= times[i]]
        if near:
            breaks.add(max(near, key=lambda i: times[i] - times[i - 1]))
    return "".join("\n" + t.lstrip() if i in breaks else t for i, t in enumerate(tokens))


def installed(models: Path) -> dict[str, str]:
    """The languages whose files are all here. Hindi is optional (docs/guides/VOICE.md)."""
    return {
        tag: model
        for tag, model in MODELS.items()
        if tag == "en-IN"
        or (
            (models / model / "model.int8.onnx").is_file()
            and (models / "piper" / f"{VOICES[tag]}.onnx").is_file()
        )
    }


def load(models: Path) -> tuple[Speak, Listen]:
    import numpy as np
    from faster_whisper import WhisperModel
    from piper import PiperVoice, SynthesisConfig

    voices = {
        tag: PiperVoice.load(models / "piper" / f"{VOICES[tag]}.onnx") for tag in installed(models)
    }

    # No sampling noise, so the same words always give the same audio.
    def steady(speed: float) -> Any:
        return SynthesisConfig(noise_scale=0.0, noise_w_scale=0.0, length_scale=1 / speed)

    whisper = WhisperModel(
        str(models / MODELS["en-IN"]), device="cpu", compute_type="int8", local_files_only=True
    )

    if "hi-IN" in voices:
        import onnx_asr

        hindi = onnx_asr.load_model(
            "nemo-conformer-ctc",
            models / MODELS["hi-IN"],
            quantization="int8",
            providers=["CPUExecutionProvider"],
        ).with_timestamps()

    def hear_hindi(samples: Any) -> str:
        heard = hindi.recognize(samples, sample_rate=16_000)
        frames = np.abs(samples[: len(samples) // 320 * 320]).reshape(-1, 320).max(axis=1)
        loud = np.flatnonzero(frames > max(0.01, 0.02 * frames.max(initial=0)))
        # Where each long quiet stretch starts, in seconds: 320 samples are 20 ms.
        quiet = np.diff(loud) * 0.02 > SENTENCE_PAUSE_SECONDS
        return as_written(broken_at(heard.tokens, heard.timestamps, loud[:-1][quiet] * 0.02))

    def resample(samples: Any, source: int, target: int) -> Any:
        size = round(len(samples) * target / source)
        spectrum = np.zeros(size // 2 + 1, dtype=complex)
        found = np.fft.rfft(samples)[: len(spectrum)]
        spectrum[: len(found)] = found
        return np.fft.irfft(spectrum, size) * size / len(samples)

    def speak(text: str, language: str, rate: int, speed: float) -> bytes:
        voice = voices[language]
        said = voice.synthesize(as_said(text), syn_config=steady(speed))
        chunks = [c.audio_int16_array for c in said]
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
        samples = resample(samples, rate, 16_000).astype(np.float32)
        if language == "hi-IN":
            return hear_hindi(samples)
        segments, _ = whisper.transcribe(
            samples,
            language=language.split("-")[0],
            beam_size=5,
            condition_on_previous_text=False,
        )
        # Its own estimate that a stretch holds no speech; it invents words there.
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.9)

    return speak, listen


def build_server(
    address: tuple[str, int], speak: Speak, listen: Listen, languages: Mapping[str, str]
) -> ThreadingHTTPServer:
    """`languages` maps each one this computer can test to its listening model."""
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
            self._json(
                200, {"status": "ok", "languages": sorted(languages), "models": dict(languages)}
            )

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
                    speed = float(asked.get("speed", 1))
                    if not 0.5 <= speed <= 2:
                        raise ValueError("the speed is out of range")
                    if not 8_000 <= rate <= 48_000 or not 0 < len(text) <= MAX_TEXT_CHARS:
                        raise ValueError("the text or the sample rate is out of range")
                    self._known(language)
                    with one_at_a_time:
                        audio = speak(text, language, rate, speed)
                    return self._send(200, audio, "audio/wav")
                if where.path == "/listen":
                    language = parse_qs(where.query).get("language", [""])[0]
                    self._known(language)
                    with one_at_a_time:
                        heard = listen(body, language)
                    return self._json(200, {"text": heard, "model": languages[language]})
            except (ValueError, KeyError, TypeError, EOFError, wave.Error) as exc:
                return self._json(422, {"error": f"{type(exc).__name__}: {exc}"[:200]})
            self._json(404, {"error": "not found"})

        @staticmethod
        def _known(language: str) -> None:
            if language not in languages:
                raise ValueError(f"only {', '.join(sorted(languages))} are available")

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
    languages = installed(args.models)
    server = build_server(("127.0.0.1", args.port), *load(args.models), languages)
    print(f"Ready on http://127.0.0.1:{args.port} for {', '.join(languages)}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    return 0
