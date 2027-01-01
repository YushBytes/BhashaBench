"""An open-source model running in Ollama on the operator's own machine.

Free by construction, which is why it needs neither the live gate nor the
spending ledger: it can reach only this machine (`LOCAL_HOSTS`), takes no key,
and refuses the one thing Ollama can run elsewhere, a `:cloud` model.

Wire format, read 2026-12-24:
  https://docs.ollama.com/api/chat       request and response fields
  https://docs.ollama.com/cloud/models   the `:cloud` suffix
The documentation gives no table of error statuses, so a refusal is reported
with its status and Ollama's own words, and not interpreted further.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx2

from app.caller.llm.errors import (
    LlmBadRequestError,
    LlmInvalidResponseError,
    LlmTimeoutError,
    LlmUnavailableError,
)
from app.caller.llm.models import LlmCapabilities, LlmRequest, LlmResponse, LlmUsage
from app.utils.timing import monotonic_seconds

PROVIDER_NAME = "ollama"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})
CONTEXT_TOKENS = 4096
"""Sent as `num_ctx`; a test-pack conversation and the rubric use about 2,000."""


def problem_with(base_url: str, model: str) -> str | None:
    """Why this configuration could leave the machine, or `None`."""
    parts = urlsplit(base_url)
    if parts.scheme != "http" or parts.hostname not in LOCAL_HOSTS:
        return f"the address must be http:// on this machine: one of {sorted(LOCAL_HOSTS)}"
    if parts.username or parts.password or parts.query or parts.path not in ("", "/"):
        return "the address must be only http://host:port"
    if not model or model.casefold().endswith("cloud"):
        return "a model installed on this machine is required, not a cloud model"
    return None


def not_ready(base_url: str, model: str) -> str | None:
    """Why the model cannot answer right now, or `None`. Loads nothing.

    https://docs.ollama.com/api/tags lists the installed models.
    """
    if problem := problem_with(base_url, model):
        return problem
    try:
        with httpx2.Client(timeout=5.0, follow_redirects=False, trust_env=False) as client:
            answer = client.get(f"{base_url.rstrip('/')}/api/tags")
        names = {str(m["name"]) for m in answer.json()["models"]}
    except (httpx2.RequestError, ValueError, KeyError, TypeError):
        return "Ollama is not running on this computer"
    if model not in names and f"{model}:latest" not in names:
        return f"the model {model} is not installed; run: ollama pull {model}"
    return None


class OllamaClient:
    """A `LlmClient` for one local model. Sends once; never retries."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        client: httpx2.AsyncClient | None = None,
    ) -> None:
        if problem := problem_with(base_url, model):
            raise ValueError(problem)
        self._url = base_url.rstrip("/") + "/api/chat"
        self._model = model
        self._timeout = timeout_seconds
        self._client = client or httpx2.AsyncClient(
            timeout=httpx2.Timeout(timeout_seconds, connect=5.0),
            # A redirect or an environment proxy would both leave the machine.
            follow_redirects=False,
            trust_env=False,
        )
        self._owns_client = client is None

    @property
    def capabilities(self) -> LlmCapabilities:
        return LlmCapabilities(
            provider=PROVIDER_NAME,
            display_name=f"Ollama, {self._model}",
            model=self._model,
            contacts_external_service=False,
            requires_credentials=False,
            supports_seed=True,
            seed_is_verifiable=False,
            supports_json_schema=True,
            context_window_tokens=CONTEXT_TOKENS,
            notes=("Runs on this machine. Costs nothing.",),
        )

    async def complete(self, request: LlmRequest) -> LlmResponse:
        options: dict[str, Any] = {
            "num_predict": request.max_output_tokens,
            "num_ctx": CONTEXT_TOKENS,
        }
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.seed is not None:
            options["seed"] = request.seed
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role.value, "content": m.content} for m in request.messages],
            "stream": False,
            "think": False,
            "options": options,
        }
        if request.response_schema is not None:
            body["format"] = request.response_schema
        started = monotonic_seconds()
        try:
            response = await self._client.post(self._url, json=body)
        except httpx2.TimeoutException as exc:
            raise LlmTimeoutError(
                f"the local model did not finish within {self._timeout:g} seconds",
                provider=PROVIDER_NAME,
                retryable=False,  # it would be as slow again
            ) from exc
        except httpx2.RequestError as exc:
            raise LlmUnavailableError(
                "Ollama is not running on this machine", provider=PROVIDER_NAME, retryable=False
            ) from exc
        latency_ms = round((monotonic_seconds() - started) * 1000, 3)
        try:
            document = response.json()
        except ValueError:
            document = None
        if response.status_code != 200:
            said = document.get("error") if isinstance(document, dict) else None
            raise LlmBadRequestError(
                f"Ollama refused the request ({response.status_code}): {str(said)[:200]}",
                provider=PROVIDER_NAME,
                status_code=response.status_code,
            )
        message = document.get("message") if isinstance(document, dict) else None
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise LlmInvalidResponseError("Ollama sent no answer", provider=PROVIDER_NAME)
        return LlmResponse(
            text=text,
            provider=PROVIDER_NAME,
            model_requested=self._model,
            model_reported=_of(str, document.get("model")),
            usage=LlmUsage(
                input_tokens=_of(int, document.get("prompt_eval_count")),
                output_tokens=_of(int, document.get("eval_count")),
            ),
            finish_reason=_of(str, document.get("done_reason")),
            latency_ms=latency_ms,
            parameters={"model": self._model, **options},
            seed_sent=request.seed is not None,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _of(kind: type, value: Any) -> Any:
    return value if isinstance(value, kind) else None


__all__ = ["LOCAL_HOSTS", "PROVIDER_NAME", "OllamaClient", "problem_with"]
