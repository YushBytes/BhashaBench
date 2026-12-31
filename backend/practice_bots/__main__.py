"""Run them all: `python -m practice_bots` from `backend/`."""

from __future__ import annotations

import os

import uvicorn

from app.caller.llm.clients.ollama import OllamaClient
from practice_bots.app import create_app

if __name__ == "__main__":
    model = OllamaClient(
        base_url=os.environ.get("PRACTICE_BOTS_OLLAMA_URL", "http://localhost:11434"),
        model=os.environ.get("PRACTICE_BOTS_MODEL", "qwen3.5:4b"),
        timeout_seconds=100,
    )
    uvicorn.run(
        create_app(model),
        # Loopback unless told otherwise: these chats have no key.
        host=os.environ.get("PRACTICE_BOTS_HOST", "127.0.0.1"),
        port=8096,
    )
