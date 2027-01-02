"""Whisper, and a Hindi model, through `voice_service`. Free, and sends nothing away."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx2

from app.transcription import audio as audio_tools
from app.transcription.base import ProviderCapabilities
from app.transcription.errors import (
    MalformedProviderResponseError,
    ProviderUnavailableError,
    TranscriptionTimeoutError,
)
from app.transcription.models import (
    AudioEncoding,
    StreamEvent,
    TranscriptionFailed,
    TranscriptionMode,
    TranscriptionRequest,
    TranscriptionResult,
)
from app.transcription.redaction import redact
from app.utils.timing import monotonic_seconds, utc_now

PROVIDER_NAME = "local"

CAPABILITIES = ProviderCapabilities(
    name=PROVIDER_NAME,
    display_name="Speech recognition on this computer",
    languages=frozenset({"en-IN", "hi-IN"}),
    batch_encodings=frozenset({AudioEncoding.WAV}),
    requires_credentials=False,
    notes=(
        "Runs on this computer and costs nothing.",
        "Takes several seconds a reply on an ordinary laptop.",
        "Hindi only when its optional files are installed (docs/guides/VOICE.md).",
        "Hindi numbers and punctuation are put back by rules, not heard.",
    ),
)


class LocalTranscriptionProvider:
    def __init__(
        self, *, base_url: str, timeout_seconds: float, client: httpx2.AsyncClient | None = None
    ) -> None:
        from app.speech.providers.local import local_client

        self._url = base_url.rstrip("/") + "/listen"
        self._timeout = timeout_seconds
        self._client = client or local_client(timeout_seconds)
        self._owns_client = client is None

    @property
    def capabilities(self) -> ProviderCapabilities:
        return CAPABILITIES

    async def transcribe_batch(self, request: TranscriptionRequest) -> TranscriptionResult:
        started = monotonic_seconds()
        try:
            response = await self._client.post(
                self._url,
                params={"language": request.language},
                content=request.audio,
                headers={"Content-Type": "audio/wav"},
            )
        except httpx2.TimeoutException as exc:
            raise TranscriptionTimeoutError(
                f"the listening tool did not finish within {self._timeout:g} seconds",
                provider=PROVIDER_NAME,
                retryable=False,  # it would be as slow again
            ) from exc
        except httpx2.RequestError as exc:
            raise ProviderUnavailableError(
                "the listening tool is not running on this computer", provider=PROVIDER_NAME
            ) from exc
        try:
            document = response.json()
            text, model = document["text"], document["model"]
            if not isinstance(text, str) or not isinstance(model, str):
                raise TypeError("the wrong kind of answer")
        except (ValueError, KeyError, TypeError) as exc:
            raise MalformedProviderResponseError(
                f"the listening tool answered {response.status_code}: "
                f"{redact(response.text)[:200]}",
                provider=PROVIDER_NAME,
                status_code=response.status_code,
            ) from exc
        return TranscriptionResult(
            text=text,
            language=request.language,
            requested_language=request.language,
            provider=PROVIDER_NAME,
            model=model,
            correlation_id=request.correlation_id,
            latency_ms=round((monotonic_seconds() - started) * 1000, 3),
            audio_duration_seconds=audio_tools.inspect(request.audio).duration_seconds,
        )

    async def transcribe_stream(
        self,
        audio: AsyncIterator[bytes],
        *,
        language: str,
        sample_rate_hz: int = 16000,
        mode: TranscriptionMode | None = None,
        correlation_id: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        yield TranscriptionFailed(
            error_type="UnsupportedFormatError",
            message="the listening tool on this computer only takes whole recordings",
            retryable=False,
            at=utc_now(),
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


__all__ = ["CAPABILITIES", "PROVIDER_NAME", "LocalTranscriptionProvider"]
