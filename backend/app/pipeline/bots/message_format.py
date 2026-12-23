"""How one bot with its own message format is spoken to, described as data.

A `MessageFormat` is an example of the JSON body the bot accepts, plus where in
that body the caller's words go and where in the bot's answer its words are. It
is read by `http_custom.py` and stored on the bot's row. It holds no
credential: the key is sealed separately, and an example that contains one is
refused, because every member of the workspace can read the example.

A path is a list of object keys and list positions: `["data", "reply"]`,
`["messages", 0, "content"]`.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

MAX_EXAMPLE_CHARS = 16_000

JsonPath = Annotated[
    list[Annotated[StrictStr, Field(max_length=200)] | Annotated[StrictInt, Field(ge=0, le=999)]],
    Field(max_length=20),
]

_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}")
_RESERVED_HEADERS = frozenset(
    {"accept", "connection", "content-length", "content-type", "cookie", "host", "keep-alive",
     "te", "trailer", "transfer-encoding", "upgrade", "user-agent", "x-correlation-id"}
)  # fmt: skip
_SECRET_NAME = re.compile(
    r"(^|[_-])(api|access|auth|secret|private)[_-]?(key|token)$|^(key|token|bearer)$"
    r"|secret|passw|authorization|credential",
    re.IGNORECASE,
)
_SETUP_ROLES = ("system", "developer")


class FormatError(ValueError):
    """A message format that cannot work, or an answer it does not describe."""


class MessageFormat(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    example: dict[str, Any] = Field(description="An example of the JSON body the bot accepts.")
    message_path: JsonPath = Field(
        min_length=1, description="Where the caller's words go in the body."
    )
    reply_path: JsonPath = Field(
        description="Where the bot's words are in its answer. Empty when the answer is only text."
    )
    session_path: JsonPath | None = Field(
        default=None, description="Where the conversation id goes in the body, if the bot has one."
    )
    reply_session_path: JsonPath | None = Field(
        default=None,
        description="Where the bot returns the conversation id, when the bot creates it. Null "
        "when BhashaBench should create one.",
    )
    key_in: Literal["bearer", "header", "none"] = Field(
        default="bearer",
        description="`bearer` sends `Authorization: Bearer <key>`, `header` sends the key as the "
        "value of `key_header`, `none` is for a bot without a key.",
    )
    key_header: str | None = Field(default=None, max_length=100)

    def problem(self) -> str | None:
        """Why this format cannot be used, or None. Never repeats the example."""
        try:
            stored = json.dumps(self.model_dump(), ensure_ascii=False, allow_nan=False)
            stored.encode("utf-8")
        except (ValueError, RecursionError):
            return "the example message holds a value JSON cannot carry"
        if "\\u0000" in stored:
            return "the message format contains a null character"
        if len(stored) > MAX_EXAMPLE_CHARS:
            return f"the message format is longer than {MAX_EXAMPLE_CHARS} characters"
        if _holds_secret(self.example):
            return (
                "the example message contains a key, token or password; remove it and use the "
                "key field, where it is encrypted"
            )
        if not isinstance(_find(self.example, self.message_path), str):
            return "message_path does not point at text in the example message"
        if self.session_path is not None:
            if self.session_path == self.message_path or not self.session_path:
                return "the message and the conversation id cannot be the same field"
            if not isinstance(_find(self.example, self.session_path), str | int | None):
                return "session_path does not point at a conversation id in the example message"
        elif self.reply_session_path is not None:
            return "reply_session_path needs session_path, the field that sends the id back"
        if (self.key_header is not None) != (self.key_in == "header"):
            return "key_header is needed when key_in is 'header', and only then"
        if self.key_header is not None and (
            not _HEADER_NAME.fullmatch(self.key_header)
            or self.key_header.lower() in _RESERVED_HEADERS
        ):
            return "key_header is not a header name a key can be sent in"
        return None


class Conversation:
    """One conversation in a bot's own format: builds each body, reads each answer."""

    def __init__(self, fmt: MessageFormat, conversation_id: str) -> None:
        self._fmt = fmt
        # None until the bot has told us the id it created.
        self._id: Any = None if fmt.reply_session_path is not None else conversation_id
        self._said: list[tuple[bool, str]] = []
        """(is the caller, words) so far, for a bot that wants the whole conversation."""

    def body(self, text: str) -> dict[str, Any]:
        fmt = self._fmt
        body = copy.deepcopy(fmt.example)
        if fmt.session_path is not None:
            _put(body, fmt.session_path, self._id)
        at = _history_position(fmt)
        if at is None:
            _put(body, fmt.message_path, text)
            return body
        # The body carries the conversation as a list of messages with roles,
        # so the bot remembers nothing: every earlier message is sent again.
        turns = _find(body, fmt.message_path[:at])
        position, inside = fmt.message_path[at], fmt.message_path[at + 1 :]
        ours = turns[position]
        roles = [t.get("role") for t in turns if isinstance(t, dict)]
        bot_role = next(
            (r for r in roles if r and r != ours["role"] and r not in _SETUP_ROLES), "assistant"
        )

        def message(from_caller: bool, words: str) -> dict[str, Any]:
            made = copy.deepcopy(ours)
            made["role"] = ours["role"] if from_caller else bot_role
            _put(made, inside, words)
            return made

        turns[:] = [
            *(t for t in turns if isinstance(t, dict) and t.get("role") in _SETUP_ROLES),
            *(message(*said) for said in self._said),
            message(True, text),
        ]
        return body

    def read(self, sent: str, answer: Any) -> str:
        """The bot's words, remembering what the next message needs.

        Raises:
            FormatError: the answer has no text, or no id, where the format says.
        """
        try:
            reply = _text_at(answer, self._fmt.reply_path)
        except FormatError as exc:
            raise FormatError(f"no text at '{_show(self._fmt.reply_path)}' ({exc})") from exc
        if self._fmt.reply_session_path is not None:
            found = _find(answer, self._fmt.reply_session_path)
            if isinstance(found, str | int) and not isinstance(found, bool) and found != "":
                self._id = found
            elif self._id is None:
                raise FormatError(f"no conversation id at '{_show(self._fmt.reply_session_path)}'")
        self._said += [(True, sent), (False, reply)]
        return reply


_MISSING = object()


def _show(path: JsonPath) -> str:
    return ".".join(str(p) for p in path) or "the whole answer"


def _find(value: Any, path: JsonPath) -> Any:
    """The value at `path`, or `_MISSING`."""
    for part in path:
        if isinstance(value, list) and isinstance(part, int):
            found = part < len(value)
        else:
            found = isinstance(value, dict) and part in value
        if not found:
            return _MISSING
        value = value[part]
    return value


def _put(value: Any, path: JsonPath, new: Any) -> None:
    """Set `path`, which exists. None removes an object key: a bot that creates
    the conversation id expects none in the first message, not a null."""
    parent = _find(value, path[:-1])
    if new is None and isinstance(parent, dict):
        del parent[path[-1]]
    else:
        parent[path[-1]] = new


def _history_position(fmt: MessageFormat) -> int | None:
    """Where in `message_path` a list of messages with roles is indexed."""
    for at in range(len(fmt.message_path) - 1, -1, -1):
        if isinstance(fmt.message_path[at], int):
            item = _find(fmt.example, fmt.message_path[: at + 1])
            if isinstance(item, dict) and isinstance(item.get("role"), str):
                return at
    return None


def _text_at(value: Any, path: JsonPath) -> str:
    """The text at `path`. A list on the way is a bot that answered in several
    parts: all of them are read, whichever position the example showed. When
    the parts carry a `role` the list is the conversation, so only the last is.
    An empty list or a null is a bot that said nothing, which is a result."""
    if not path:
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        raise FormatError("the value is not text")
    head, rest = path[0], path[1:]
    if isinstance(head, str):
        if not isinstance(value, dict) or head not in value:
            raise FormatError(f"no field '{head}'")
        return _text_at(value[head], rest)
    if not isinstance(value, list):
        raise FormatError("a list was expected")
    if value and all(isinstance(item, dict) and "role" in item for item in value):
        return _text_at(value[-1], rest)
    parts: list[str] = []
    problem: FormatError | None = None
    for item in value:
        try:
            parts.append(_text_at(item, rest))
        except FormatError as exc:  # a picture or a button between two texts
            problem = exc
    if not parts and problem is not None:
        raise problem
    return "\n".join(p for p in parts if p)


def _holds_secret(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            (isinstance(v, str) and v.strip() != "" and _SECRET_NAME.search(k)) or _holds_secret(v)
            for k, v in value.items()
        )
    return isinstance(value, list) and any(_holds_secret(v) for v in value)


__all__ = ["Conversation", "FormatError", "MessageFormat"]
