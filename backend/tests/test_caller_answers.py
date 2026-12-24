"""Reading clock times, and matching a reply against the owner's answer."""

from __future__ import annotations

import pytest

from app.caller.answers import states_answer, times_in


@pytest.mark.parametrize(
    ("text", "hours"),
    [
        ("10 AM", [{10}]),
        ("at 10:00 a.m.", [{10}]),
        ("सुबह 10 बजे", [{10}]),
        ("सुबह १० बजे", [{10}]),
        ("शाम 6 बजे", [{18}]),
        ("दोपहर 12 बजे", [{12}]),
        ("रात 9 बजे", [{21}]),
        ("subah 10 baje", [{10}]),
        ("12 AM", [{0}]),
        ("18:00", [{18}]),
        ("10 बजे", [{10, 22}]),
        ("9 to 6 PM", [{9, 21}, {18}]),
        ("10 in the morning", [{10}]),
        ("It costs 500 rupees for 2 people, call 9876501234", []),
        ("on 24/12/2026", []),
        ("99:99", []),
    ],
)
def test_times(text: str, hours: list[set[int]]) -> None:
    assert [{m // 60 for m in t} for t in times_in(text)] == hours


@pytest.mark.parametrize(
    ("answer", "reply"),
    [
        ("500", "A visit costs ₹500."),
        ("₹500", "500 rupees"),
        ("1,500", "It is Rs. 1500/-"),
        ("500", "एक बार मिलने के ५०० रुपये लगते हैं।"),
        ("9 AM to 6 PM", "We are open from 9 to 6 PM."),
        ("9 AM, 6 PM", "सुबह 9 बजे से शाम 6 बजे तक।"),
        ("9 AM to 6 PM", "09:00-18:00"),
        ("Monday to Saturday, 9 AM", "We open at 9 AM, Monday through Saturday."),
        ("Dr. Meera Joshi", "You would see Doctor Meera Joshi."),
        ("डॉ. मीरा जोशी", "आप डॉक्टर मीरा जोशी से मिलेंगे।"),
        ("98765 01234", "Call 9876501234."),
    ],
)
def test_a_right_answer_in_other_words(answer: str, reply: str) -> None:
    assert states_answer(reply, answer)


@pytest.mark.parametrize(
    ("answer", "reply"),
    [
        ("500", "It costs ₹1500."),
        ("500", "It costs ₹50."),
        ("500", "Please ask at the desk."),
        ("9 AM to 6 PM", "We are open from 9 AM to 8 PM."),
        ("9 AM", "We open at 9 PM."),
        ("Monday to Saturday, 9 AM", "We open at 9 AM, Monday to Friday."),
        ("Dr. Meera Joshi", "Dr. Arjun Rao will see you."),
        ("500", ""),
    ],
)
def test_a_wrong_or_missing_answer(answer: str, reply: str) -> None:
    assert not states_answer(reply, answer)
