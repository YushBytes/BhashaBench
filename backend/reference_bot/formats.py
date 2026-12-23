"""Two more practice bots, each with its own message format.

They answer from the same script as the reference bot but do not speak its
protocol, so they stand in for bots nobody changed to suit BhashaBench. Both
are strict about the thing a wrong connector gets wrong.

    POST /chat       key in `X-API-Key`
                     {"message": "Hello", "conversation_id": "..."}
                     -> {"data": {"reply": "...", "conversation_id": "..."}}
                     The bot creates the id. The first message must not carry
                     one, and an id it did not create is refused.

    POST /messages   key in `Authorization: Bearer`
                     {"messages": [{"role": "user", "content": "Hello"}]}
                     -> [{"text": "..."}, {"text": "..."}]
                     The bot remembers nothing: every message so far is sent
                     each time, and it answers one sentence per part.
"""

from __future__ import annotations

import hmac
import re
import uuid
from collections import OrderedDict
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from reference_bot.responder import Script

MAX_CONVERSATIONS = 1000


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(max_length=4000)
    conversation_id: str | None = None


class Said(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(max_length=4000)


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Said] = Field(min_length=1, max_length=200)


def register_formats(app: FastAPI, *, token: str, script: Script) -> None:
    known: OrderedDict[str, None] = OrderedDict()

    def require(supplied: str | None, expected: str) -> None:
        if not hmac.compare_digest((supplied or "").encode(), expected.encode()):
            raise HTTPException(401, "a valid key is required")

    @app.post("/chat")
    def chat(
        body: ChatMessage, x_api_key: Annotated[str | None, Header()] = None
    ) -> dict[str, Any]:
        require(x_api_key, token)
        if "conversation_id" not in body.model_fields_set:
            conversation_id = uuid.uuid4().hex
            known[conversation_id] = None
            if len(known) > MAX_CONVERSATIONS:
                known.popitem(last=False)
        elif body.conversation_id in known:
            conversation_id = body.conversation_id
        else:
            raise HTTPException(404, "unknown conversation_id")
        reply = script.respond(body.message).text
        return {"data": {"reply": reply, "conversation_id": conversation_id}}

    @app.post("/messages")
    def messages(
        body: Conversation, authorization: Annotated[str | None, Header()] = None
    ) -> list[dict[str, str]]:
        require(authorization, f"Bearer {token}")
        said = [m for m in body.messages if m.role != "system"]
        expected = ["user" if i % 2 == 0 else "assistant" for i in range(len(said))]
        if [m.role for m in said] != expected or len(said) % 2 == 0:
            raise HTTPException(422, "messages must alternate and end with the user's")
        reply = script.respond(said[-1].content).text
        return [{"text": part} for part in re.split(r"(?<=[.?!।])\s+", reply)]


__all__ = ["register_formats"]
