"""Their chats: `POST /shop/chat`, or `POST /shop-faulty/chat` for the broken one.

A free local model writes every reply, so apart from the planted faults its
mistakes are its own. The message format is a plain one an owner might have:
`{"message", "chat_id"}` in, `{"answer", "chat_id"}` out.
"""

from __future__ import annotations

import uuid
from collections import OrderedDict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.caller.llm.errors import LlmError
from app.caller.llm.models import LlmMessage, LlmRequest, LlmRole
from app.caller.llm.protocol import LlmClient
from app.utils.timing import today_in_india
from practice_bots.businesses import BUSINESSES, instructions

MAX_CHATS = 500
MAX_MESSAGES = 30
"""Both keep memory small. Chats live in memory, and a restart forgets them."""


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    chat_id: str | None = Field(default=None, max_length=64)


class ChatOut(BaseModel):
    chat_id: str
    answer: str


def create_app(model: LlmClient) -> FastAPI:
    app = FastAPI(title="Practice bots (demo)")
    chats: OrderedDict[tuple[str, str], list[LlmMessage]] = OrderedDict()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/{bot}/chat")
    async def chat(bot: str, body: ChatIn) -> ChatOut:
        business = bot.removesuffix("-faulty")
        if business not in BUSINESSES:
            raise HTTPException(404, "There is no such bot.")
        known = body.chat_id is not None and (bot, body.chat_id) in chats
        chat_id = body.chat_id if known and body.chat_id else uuid.uuid4().hex
        history = [*chats.get((bot, chat_id), []), LlmMessage(LlmRole.USER, body.message)]
        system = (
            f"{instructions(business, faulty=bot != business)}\n"
            f"Today is {today_in_india():%A, %d %B %Y}."
        )
        try:
            response = await model.complete(
                LlmRequest(
                    messages=(LlmMessage(LlmRole.SYSTEM, system), *history[-MAX_MESSAGES:]),
                    max_output_tokens=200,
                    temperature=0.0,
                )
            )
        except LlmError as exc:
            raise HTTPException(503, "The assistant is not available right now.") from exc
        answer = response.text.strip()
        chats[bot, chat_id] = [*history, LlmMessage(LlmRole.ASSISTANT, answer)][-MAX_MESSAGES:]
        chats.move_to_end((bot, chat_id))
        if len(chats) > MAX_CHATS:
            chats.popitem(last=False)
        return ChatOut(chat_id=chat_id, answer=answer)

    return app
