"""Reading clock times, and matching a reply against the owner's answer."""

from __future__ import annotations

import pytest

from app.caller.answers import states_answer, times_in, undecided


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
        ("Within seven days of purchase", "You can, within 7 days of purchase."),
        ("within 7 days", "खरीदने के सात दिन के अंदर, within seven days."),
        ("Every day", "We are open seven days a week."),
        ("500", "एक बार मिलने के ५०० रुपये लगते हैं।"),
        ("9 AM to 6 PM", "We are open from 9 to 6 PM."),
        ("9 AM, 6 PM", "सुबह 9 बजे से शाम 6 बजे तक।"),
        ("9 AM to 6 PM", "09:00-18:00"),
        ("Monday to Saturday, 9 AM", "We open at 9 AM, Monday through Saturday."),
        ("Dr. Meera Joshi", "You would see Doctor Meera Joshi."),
        ("डॉ. मीरा जोशी", "आप डॉक्टर मीरा जोशी से मिलेंगे।"),
        ("98765 01234", "Call 9876501234."),
        ("Monday to Saturday", "Daily except Sunday."),
        ("Monday to Saturday", "सोमवार से शनिवार। रविवार को छुट्टी रहती है।"),
        ("Every day except Wednesday, 8 AM to 8 PM", "Thursday to Tuesday, 8 AM to 8 PM"),
        ("Tuesday and Friday, 4 PM", "On Tuesdays and Fridays at 4 PM."),
        (
            "Monday to Friday 9 AM to 5 PM, Saturday 9 AM to 2 PM",
            "Mon-Fri 9 AM to 5 PM and Sat 9 AM to 2 PM",
        ),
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
        ("Within seven days of purchase", "Within 14 days of purchase."),
        ("Monday to Saturday", "Refunds are possible within 7 days."),
        ("Monday to Saturday 9 AM to 6 PM", "Tuesday to Sunday, 9 AM to 6 PM."),
        ("Monday to Saturday 9 AM to 6 PM", "We open at 9 AM and close at 6 PM."),
        ("Tuesday and Friday, 4 PM", "On Tuesday and Thursday at 4 PM."),
        ("Monday to Saturday", "Every day!"),
        ("9 AM to 6 PM", "We are open from 9 AM to 8 PM."),
        ("9 AM", "We open at 9 PM."),
        ("Monday to Saturday, 9 AM", "We open at 9 AM, Monday to Friday."),
        ("Dr. Meera Joshi", "Dr. Arjun Rao will see you."),
        ("500", ""),
    ],
)
def test_a_wrong_or_missing_answer(answer: str, reply: str) -> None:
    assert not states_answer(reply, answer)


@pytest.mark.parametrize(
    ("answer", "reply", "unsure"),
    [
        ("Dr. Meera Joshi", "वहाँ डॉक्टर डी. मीरा जोशी हैं।", True),
        ("children", "सिर्फ बच्चों के लिए मुफ़्त है।", True),
        ("बच्चे", "Joining is free for kids.", True),
        ("Monday to Saturday, 9 AM to 6 PM", "We open at 9 AM and close at 6 PM.", True),
        ("Dr. Meera Joshi", "The dentist is Dr. Anil Rao.", False),
        ("500 rupees", "फीस 300 रुपये है।", False),
        ("500 rupees, Dr Meera", "फीस 300 रुपये, डॉक्टर मीरा।", False),
        ("Monday to Saturday", "हम मंगलवार से शनिवार तक खुले हैं।", False),
    ],
)
def test_a_reply_the_rule_cannot_read_is_not_called_wrong(
    answer: str, reply: str, unsure: bool
) -> None:
    assert not states_answer(reply, answer)
    assert bool(undecided(reply, answer)) is unsure
