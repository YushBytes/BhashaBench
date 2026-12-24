"""Reads the list of bookings a bot's owner lets us see.

One `GET` through the text adapter's own guarded request, so the outbound
rules, the pinned address, no redirects and the time limit all hold here too.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.evaluation.bookings import has_list
from app.pipeline.bots.http_text import HttpTextBotAdapter
from app.pipeline.errors import BotProtocolError

NAME = "booking_list"


class BookingList(HttpTextBotAdapter):
    max_body_bytes = 1024 * 1024

    def _auth(self) -> dict[str, str]:
        return super()._auth() if self._config.token.get_secret_value() else {}

    async def read(self) -> Any:
        """The list as parsed JSON. Raises a `BotAdapterError` when it cannot be read."""
        self._base = self._config.base_url  # the exact address, trailing slash included
        status, payload, _, _ = await self._request(
            "GET", "", correlation_id=str(uuid.uuid4()), retry_on_transient_status=True
        )
        if not 200 <= status < 300:
            raise self._failure(status, None, "show the bookings")
        if not has_list(payload):
            raise BotProtocolError("the answer is not a JSON list of bookings", adapter=NAME)
        return payload


__all__ = ["BookingList"]
