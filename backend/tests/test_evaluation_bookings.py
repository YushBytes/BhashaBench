"""Finding one conversation's booking in the owner's list, whatever its shape."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.evaluation.bookings import compare

TODAY = date(2026, 12, 24)  # a Thursday
SAVED = {"status": "saved", "wrong": []}


def _compare(before: Any, after: Any, **rest: Any) -> dict[str, Any]:
    names = {"Rahul Sharma", "राहुल शर्मा"}
    return compare(before, after, names=names, time="10 AM", today=TODAY, **rest)


@pytest.mark.parametrize(
    "booking",
    [
        {"name": "Rahul Sharma", "date": "2026-12-25", "time": "10:00"},
        {"name": "राहुल", "slot": "2026-12-25T10:00:00+05:30"},
        {"patient": {"name": "RAHUL"}, "start": "2026-12-25T04:30:00Z"},
        {"name": "Rahul", "start": "2026-12-25 10:00:00"},
        {"name": "Rahul", "when": "Friday, 25 December, 10 AM"},
        {"name": "Rahul", "date": "25/12/2026", "time": "10:00:00"},
        {"name": "Rahul", "date": "25/12/2026", "slot": "10:00 - 10:30"},
        ["Rahul", "2026-12-25", "10:00 AM", 7],
    ],
)
def test_the_booking_is_found(booking: Any) -> None:
    other = {"name": "Asha", "date": "2026-12-26", "time": "11:00"}
    assert _compare([other], [other, booking]) == SAVED
    assert _compare({"data": {"items": []}}, {"data": {"items": [booking]}}) == SAVED


@pytest.mark.parametrize(
    ("change", "wrong"),
    [
        ({"date": "2026-12-28"}, ["day"]),
        ({"time": "22:00"}, ["time"]),
        ({"name": None}, ["name"]),
        ({"date": "2026-12-28", "time": "09:00"}, ["day", "time"]),
        # Made at 10 AM, which is not when the visit is.
        ({"time": "11:00", "created_at": "2026-12-24T10:00:00+05:30"}, ["time"]),
    ],
)
def test_a_wrong_detail_is_named(change: dict[str, Any], wrong: list[str]) -> None:
    booking = {"name": "Rahul", "date": "2026-12-25", "time": "10:00", **change}
    assert _compare([], [booking]) == {"status": "saved", "wrong": wrong}


def test_an_old_booking_with_the_same_details_does_not_count() -> None:
    old = {"id": 1, "name": "Rahul", "slots": [{"date": "2026-12-25", "time": "10:00"}]}
    days = {"days": [{"date": "2026-12-25", "bookings": [old]}]}
    stranger = {"id": 2, "name": "Asha", "date": "2026-12-28", "time": "17:00"}
    assert _compare([old], [old]) == {"status": "missing"}
    assert _compare([old], [stranger, old]) == {"status": "missing"}
    assert _compare(days, days) == {"status": "missing"}
    # The same details again, newest first, are a new booking.
    assert _compare([old], [{**old, "id": 3}, old]) == SAVED
    assert _compare([old], [old, old]) == SAVED


def test_a_change_the_caller_accepted_is_not_wrong() -> None:
    booking = {"name": "Rahul", "date": "2026-12-25", "time": "11:00"}
    assert _compare([], [booking], accepted=["time"]) == SAVED
