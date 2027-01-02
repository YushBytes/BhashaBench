"""Piper on this computer, through `voice_service`. Free, and sends nothing away."""

from __future__ import annotations

import httpx2

from app.speech.base import SynthesisCapabilities, VoiceDescriptor
from app.speech.errors import (
    MalformedSpeechResponseError,
    SpeechProviderUnavailableError,
    SpeechTimeoutError,
)
from app.speech.models import AudioContainer, AudioEncodingName, SpeechRequest, SpeechResult
from app.transcription import audio as audio_tools
from app.transcription.errors import TranscriptionError
from app.transcription.redaction import redact
from app.utils.timing import monotonic_seconds

PROVIDER_NAME = "local"
LANGUAGES = frozenset({"en-IN", "hi-IN"})
MODEL = "piper"
VOICES = {"en-IN": "ljspeech", "hi-IN": "rohan"}

CAPABILITIES = SynthesisCapabilities(
    name=PROVIDER_NAME,
    display_name="Piper on this computer",
    languages=LANGUAGES,
    voices=(
        VoiceDescriptor(name="ljspeech", gender="female", character="English (US accent)"),
        VoiceDescriptor(name="rohan", gender="male", character="Hindi"),
    ),
    models=frozenset({MODEL}),
    default_model=MODEL,
    containers=frozenset({AudioContainer.WAV}),
    encodings=frozenset({AudioEncodingName.LINEAR_PCM}),
    sample_rates=frozenset({8000, 16000, 22050, 24000, 44100, 48000}),
    speed_range=(0.5, 2.0),
    requires_credentials=False,
    serialises_requests=True,
    notes=(
        "Runs on this computer and costs nothing.",
        "English in one voice with a US accent, not an Indian one.",
        "Hindi only when its optional files are installed (docs/guides/VOICE.md).",
    ),
)


def local_client(timeout_seconds: float) -> httpx2.AsyncClient:
    # A redirect or an environment proxy would both leave the machine.
    return httpx2.AsyncClient(
        timeout=httpx2.Timeout(timeout_seconds, connect=5.0),
        follow_redirects=False,
        trust_env=False,
    )


class LocalSynthesisProvider:
    def __init__(
        self, *, base_url: str, timeout_seconds: float, client: httpx2.AsyncClient | None = None
    ) -> None:
        self._url = base_url.rstrip("/") + "/speak"
        self._timeout = timeout_seconds
        self._client = client or local_client(timeout_seconds)
        self._owns_client = client is None

    @property
    def capabilities(self) -> SynthesisCapabilities:
        return CAPABILITIES

    async def synthesise(self, request: SpeechRequest) -> SpeechResult:
        speed = request.speed if isinstance(request.speed, int | float) else 1.0
        started = monotonic_seconds()
        try:
            response = await self._client.post(
                self._url,
                json={
                    "text": request.text,
                    "language": request.language,
                    "sample_rate_hz": request.audio.sample_rate_hz,
                    "speed": speed,
                },
            )
        except httpx2.TimeoutException as exc:
            raise SpeechTimeoutError(
                f"the speech tool did not finish within {self._timeout:g} seconds",
                provider=PROVIDER_NAME,
                retryable=False,  # it would be as slow again
            ) from exc
        except httpx2.RequestError as exc:
            raise SpeechProviderUnavailableError(
                "the speech tool is not running on this computer", provider=PROVIDER_NAME
            ) from exc
        if response.status_code != 200:
            raise MalformedSpeechResponseError(
                f"the speech tool answered {response.status_code}: {redact(response.text)[:200]}",
                provider=PROVIDER_NAME,
                status_code=response.status_code,
            )
        try:
            measured = audio_tools.inspect(response.content)
        except TranscriptionError as exc:
            raise MalformedSpeechResponseError(
                f"the speech tool did not return audio: {exc}", provider=PROVIDER_NAME
            ) from exc
        return SpeechResult(
            audio=response.content,
            container=AudioContainer.WAV,
            content_type="audio/wav",
            provider=PROVIDER_NAME,
            model=MODEL,
            voice=VOICES[request.language],
            language=request.language,
            requested_language=request.language,
            speed=speed,
            latency_ms=round((monotonic_seconds() - started) * 1000, 3),
            size_bytes=len(response.content),
            sample_rate_hz=measured.sample_rate_hz,
            channels=measured.channels,
            duration_seconds=measured.duration_seconds,
            requested_sample_rate_hz=request.audio.sample_rate_hz,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


__all__ = ["CAPABILITIES", "LANGUAGES", "PROVIDER_NAME", "LocalSynthesisProvider", "local_client"]
