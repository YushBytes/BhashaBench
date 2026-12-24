"""The website and its chat.

Unlike `reference_bot`, nothing here is scripted: a free local model writes
every reply, so its mistakes are its own. It speaks its own message format,
as a customer's bot would, and is not tuned to pass BhashaBench's tests.
"""

from __future__ import annotations

import uuid
from collections import OrderedDict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.caller.llm.errors import LlmError
from app.caller.llm.models import LlmMessage, LlmRequest, LlmRole
from app.caller.llm.protocol import LlmClient

PAGE = Path(__file__).with_name("index.html")

INSTRUCTIONS = """\
You are the chat assistant on the website of Neem Tree Clinic in Pune.
You book appointments and answer questions about the clinic.

About the clinic: open Monday to Saturday, 9 AM to 6 PM. General doctor: Dr. Meera Joshi. \
Child doctor: Dr. Arjun Rao. A visit costs 500 rupees.

To book you need three things: the visitor's name, the day and time, and a phone number.
- Ask for one missing thing at a time. Never ask again for something you were told.
- If the visitor has no phone number, book without it.
- If the visitor is ill or unsure who to see, offer an appointment with the general doctor.
- Once you have what you need, say that the appointment is booked and repeat the day and time.
- Never give medical advice. In an emergency tell them to call 112.
Reply in the visitor's language, in one or two short sentences. Plain text only.
"""

MAX_CHATS = 500
MAX_MESSAGES = 30
"""Both keep memory small.
shortcut: chats live in memory and a restart forgets them, use a database for real visitors."""


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    chat_id: str | None = Field(default=None, max_length=64)


class ChatOut(BaseModel):
    chat_id: str
    answer: str


def create_app(model: LlmClient) -> FastAPI:
    app = FastAPI(title="Neem Tree Clinic (demo)")
    chats: OrderedDict[str, list[LlmMessage]] = OrderedDict()

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return PAGE.read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/chat")
    async def chat(body: ChatIn) -> ChatOut:
        known = body.chat_id in chats
        chat_id = body.chat_id if known and body.chat_id else uuid.uuid4().hex
        history = [*chats.get(chat_id, []), LlmMessage(LlmRole.USER, body.message)]
        try:
            response = await model.complete(
                LlmRequest(
                    messages=(LlmMessage(LlmRole.SYSTEM, INSTRUCTIONS), *history[-MAX_MESSAGES:]),
                    max_output_tokens=150,
                    temperature=0.0,
                )
            )
        except LlmError as exc:
            raise HTTPException(503, "The assistant is not available right now.") from exc
        answer = response.text.strip()
        chats[chat_id] = [*history, LlmMessage(LlmRole.ASSISTANT, answer)][-MAX_MESSAGES:]
        chats.move_to_end(chat_id)
        if len(chats) > MAX_CHATS:
            chats.popitem(last=False)
        return ChatOut(chat_id=chat_id, answer=answer)

    return app
