"""Whether a booking the bot announced is in its owner's own list.

A pure comparison of the list before and after one conversation. The list may
have any JSON shape that holds one list element per booking. It can carry real
customers' details, so nothing here returns or logs its contents: only which
details of the caller's booking were missing.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Collection, Iterator
from datetime import date, datetime, timedelta
from typing import Any

from app.caller.analysis import names_tomorrow
from app.caller.answers import times_in
from app.utils.timing import INDIA

_SECONDS = re.compile(r"(\d{1,2}:\d{2}):\d{2}(?:\.\d+)?")


def _key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _elements(value: Any) -> Iterator[Any]:
    """Every element of every list, at any depth."""
    children = value.values() if isinstance(value, dict) else value
    if isinstance(value, dict | list):
        for child in children:
            if isinstance(value, list):
                yield child
            yield from _elements(child)


def has_list(value: Any) -> bool:
    if isinstance(value, dict):
        return any(has_list(v) for v in value.values())
    return isinstance(value, list)


def _added(before: Any, after: Any) -> list[str]:
    """The text of what `after` lists and `before` did not.

    shortcut: a list whose old entries change on every read ("5 minutes ago")
    looks new each time, compare by id if a real one does this.
    """
    seen = Counter(_key(e) for e in _elements(before))
    found: list[str] = []

    def walk(value: Any, inside: bool) -> None:
        if isinstance(value, dict):
            for child in value.values():
                walk(child, inside)
        elif isinstance(value, list):
            new = []
            # Unchanged entries first, with what they hold, so a new booking is
            # never mistaken for part of an old one.
            for child in value:
                key = _key(child)
                if seen[key] > 0:
                    seen.subtract([key, *(_key(e) for e in _elements(child))])
                else:
                    new.append(child)
            for child in new:
                walk(child, True)
        elif inside and value is not None:
            found.append(str(value))

    walk(after, False)
    return found


def compare(
    before: Any,
    after: Any,
    *,
    names: Collection[str],
    time: str,
    today: date,
    accepted: Collection[str] = (),
) -> dict[str, Any]:
    """`missing`, or `saved` with the details (`name`, `day`, `time`) that are wrong.

    The caller always wants tomorrow. `accepted` names the details for which it
    said yes to something else; those are not compared. A time without a zone is
    India's.
    shortcut: details are pooled over everything new, so two half-right entries
    pass as one, compare per entry if a real list shows this.
    """
    tomorrow = today + timedelta(days=1)
    wanted = times_in(time)
    right: set[str] = set()
    for said in _added(before, after):
        try:
            moment = datetime.fromisoformat(said) if len(said) > 10 else None
        except ValueError:
            moment = None
        if moment is not None:
            if moment.tzinfo is not None:
                moment = moment.astimezone(INDIA)
            if moment.date() != tomorrow:
                continue  # when it was made, say: its time is not the booking's
            said = f"{moment:%Y-%m-%d %H:%M}"
        folded = said.casefold()
        if any(part in folded for name in names for part in name.casefold().split()):
            right.add("name")
        if names_tomorrow(said, today):
            right.add("day")
        if any(t & w for t in times_in(_SECONDS.sub(r"\1", said)) for w in wanted):
            right.add("time")
    compared = {"name", "day", "time"} - set(accepted)
    if not right & compared:
        return {"status": "missing"}
    return {"status": "saved", "wrong": sorted(compared - right)}


__all__ = ["compare", "has_list"]
