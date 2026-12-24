"""Run the clinic website: `python -m clinic_bot` from `backend/`."""

from __future__ import annotations

import os

import uvicorn

from app.caller.llm.clients.ollama import OllamaClient
from clinic_bot.app import create_app

if __name__ == "__main__":
    model = OllamaClient(
        base_url=os.environ.get("CLINIC_BOT_OLLAMA_URL", "http://localhost:11434"),
        model=os.environ.get("CLINIC_BOT_MODEL", "qwen3.5:4b"),
        timeout_seconds=100,
    )
    uvicorn.run(
        create_app(model),
        # Loopback unless told otherwise: the chat has no key, like any website's.
        host=os.environ.get("CLINIC_BOT_HOST", "127.0.0.1"),
        port=8095,
    )
