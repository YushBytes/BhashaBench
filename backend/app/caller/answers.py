"""Clock times in a reply, and whether a reply states an expected answer.

Deterministic, and only as clever as its patterns: digits, clock times and
words are compared. Of numbers written as words only a short count of time is
read ("seven days"); "five hundred" counts as not giving the number.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_MORNING = "सुबह|सवेरे|subah"
_NOON = "दोपहर|dopahar"
_EVENING = "शाम|shaam|sham"
_NIGHT = "रात|raat"
_AM = r"a\.?m\b\.?|in the morning"
_PM = r"p\.?m\b\.?|in the (?:afternoon|evening)"
_TIME = re.compile(
    rf"(?:(?P<part>{_MORNING}|{_NOON}|{_EVENING}|{_NIGHT})\s*(?:(?:के|को|ke|ko)\s+)?)?"
    r"(?<![\d.:])(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?(?![\d:])\s*"
    rf"(?P<suffix>{_AM}|{_PM}|o'clock|बजे|baje\b)?"
    # "9 to 6 PM" and "9-6 बजे": the first number is a time as well.
    r"(?P<range>(?=\s*(?:[-\u2013\u2014]|to\b|से|se\b)\s*(?:शाम\s*|रात\s*|shaam\s*|raat\s*)?\d{1,2}(?::\d{2})?\s*"
    r"(?:[ap]\.?m\b|बजे|baje\b)))?",
    re.IGNORECASE,
)
WEEKDAYS = (
    ("monday", "mon", "सोमवार", "somvar", "somwar", "somvaar", "somwaar"),
    ("tuesday", "tue", "tues", "मंगलवार", "mangalvar", "mangalwar"),
    ("wednesday", "wed", "बुधवार", "budhvar", "budhwar"),
    ("thursday", "thu", "thurs", "गुरुवार", "गुरूवार", "बृहस्पतिवार", "guruvar", "guruwar"),
    ("friday", "fri", "शुक्रवार", "shukravar", "shukrawar"),
    ("saturday", "sat", "शनिवार", "shanivar", "shaniwar"),
    ("sunday", "sun", "रविवार", "इतवार", "itvaar", "itwaar", "ravivar", "raviwar"),
)
_DAY_OF = {
    unicodedata.normalize("NFKC", name): n for n, names in enumerate(WEEKDAYS) for name in names
}
_DAY = rf"(?<!\w)(?:{'|'.join(sorted(_DAY_OF, key=len, reverse=True))})s?(?!\w)"
_DAYS = rf"{_DAY}(?:\s*(?:,|&|and|or|और|aur|या|ya)\s*{_DAY})*"
_DAY_RANGE = re.compile(
    rf"({_DAY})\s*(?:to|till|until|through|thru|[-\u2013\u2014]|से|se)\s*({_DAY})"
)
_EVERY_DAY = re.compile(
    r"\b(?:every ?day|any day|daily|all days|(?:all|open) 7 days|7 days (?:a|per) week|all week|"
    r"roz\b|roj\b|har din|saaton din|saton din)|रोज़|रोज|हर दिन|प्रतिदिन|सातों दिन"
)
_CLOSED = re.compile(
    rf"(?:\b(?:closed|except|excluding|apart from|other than|but not)\W+(?:(?:on|for|every)\W+)?"
    rf"(?P<after>{_DAYS}))"
    rf"|(?P<before>{_DAYS})\W*(?:(?:को|ko|के दिन|ke din|is|are|we are|we're|hum|हम)\W+)*"
    r"(?:बंद|छुट्टी|छोड़कर|के अलावा|(?:band|ch?hutt?i|ch?hod ?kar|ke alawa|ke alava|closed|holiday)\b)"
)
ALL_DAYS = frozenset(range(7))
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_PARTS = re.compile(r",(?!\d)|[;\n]")
_HINDI = re.compile(r"[\u0900-\u097F]")
_TITLES = {"dr", "doctor", "mr", "mrs", "ms", "डॉ", "डॉक्टर"}
_FILLER = _TITLES | {"a", "an", "the", "to", "and", "is", "are", "at", "from", "on", "of"}
_FILLER |= {"से", "और", "तक", "है", "हैं"}


_COUNT_OF_TIME = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "twelve": 12, "fourteen": 14, "fifteen": 15, "thirty": 30,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "दस": 10,
    "teen": 3, "paanch": 5, "saat": 7, "das": 10,
}  # fmt: skip
_COUNTED = re.compile(
    rf"(?<!\w)(?:{'|'.join(unicodedata.normalize('NFKC', w) for w in _COUNT_OF_TIME)})"
    r"(?=[\s-]+(?:(?:working|business|calendar)\s+)?"
    r"(?:days?|weeks?|hours?|minutes?|months?|years?|din|ghante|hafte|दिन|घंटे|हफ्ते|महीने)(?!\w))"
)


def _fold(text: str) -> str:
    """Case, width and digit script removed: int() reads any script's digits."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = re.sub(r"\d", lambda m: str(int(m.group())), folded)
    return _COUNTED.sub(lambda m: str(_COUNT_OF_TIME[m.group()]), folded)


def _minutes(match: re.Match[str]) -> frozenset[int] | None:
    """Minutes past midnight this may mean, or `None` when it is not a time."""
    hour, minute = int(match["hour"]), int(match["minute"] or 0)
    part, suffix = match["part"] or "", match["suffix"] or ""
    if not (part or suffix or match["minute"] or match["range"] is not None):
        return None
    if hour > 23 or minute > 59:
        return None
    if hour == 0 or hour > 12:
        return frozenset({hour * 60 + minute})
    morning, evening = (hour % 12) * 60 + minute, (hour % 12 + 12) * 60 + minute
    if re.fullmatch(_AM, suffix) or re.fullmatch(_MORNING, part):
        return frozenset({morning})
    if re.fullmatch(_PM, suffix) or re.fullmatch(_EVENING, part):
        return frozenset({evening})
    if re.fullmatch(_NOON, part):
        return frozenset({morning if hour == 11 else evening})
    if re.fullmatch(_NIGHT, part):
        return frozenset({evening if 7 <= hour <= 11 else morning})
    return frozenset({morning, evening})


def times_in(text: str) -> tuple[frozenset[int], ...]:
    """Each time stated, as the minutes past midnight it may mean."""
    found = (_minutes(m) for m in _TIME.finditer(_fold(text)))
    return tuple(dict.fromkeys(t for t in found if t is not None))


def second_times(text: str, wanted: str) -> list[frozenset[int]]:
    """The times in `text` that are not `wanted`.

    Of a range, like opening hours or "moved from 5 PM to 10 AM", only "10 AM
    to 3 PM" counts: it starts at `wanted` and is longer than a visit.
    """
    folded = _fold(text)
    spots = [(m, t) for m in _TIME.finditer(folded) if (t := _minutes(m)) is not None]
    want = frozenset().union(*times_in(wanted))
    found = []
    while spots:
        match, time = spots.pop(0)
        between = folded[match.end() : spots[0][0].start()] if spots else ""
        if re.fullmatch(r"\s*(?:to|till|until|[-\u2013\u2014]|से|se)\s*", between):
            end = spots.pop(0)[1]
            if time & want and not any(0 < b - a <= 60 for a in time & want for b in end):
                found.append(end)
        elif not time & want:
            found.append(time)
    return found


@dataclass(frozen=True, slots=True)
class Days:
    """The weekdays a text speaks of, Monday as 0."""

    open: frozenset[int]
    """From "Monday to Friday" or "every day", minus the days it excludes."""
    closed: frozenset[int]
    named: frozenset[int]
    """One by one: an open day, or just the day of a booking."""

    @property
    def is_schedule(self) -> bool:
        return bool(self.open or self.closed)


_NO_DAYS = Days(frozenset(), frozenset(), frozenset())


def _each(text: str) -> set[int]:
    found = (m.group() for m in re.finditer(_DAY, text))
    return {_DAY_OF[d] if d in _DAY_OF else _DAY_OF[d.removesuffix("s")] for d in found}


def without_day_ranges(text: str) -> str:
    return _DAY_RANGE.sub(" ", unicodedata.normalize("NFKC", text).casefold())


def days_in(text: str) -> Days:
    """shortcut: one schedule per text, so "the shop is open daily, the lab on
    weekdays" reads as daily. Split by subject if real bots answer like this."""
    folded = _fold(text)
    opened: set[int] = set(ALL_DAYS) if _EVERY_DAY.search(folded) else set()
    for first, last in _DAY_RANGE.findall(folded):
        start, end = _each(first).pop(), _each(last).pop()
        opened |= {(start + n) % 7 for n in range((end - start) % 7 + 1)}
    rest = _DAY_RANGE.sub(" # ", folded)
    closed = {d for m in _CLOSED.finditer(rest) for d in _each(m["after"] or m["before"])}
    named = _each(_CLOSED.sub(" ", rest))
    return Days(frozenset(opened - closed), frozenset(closed), frozenset(named))


def days_agree(reply: str, answer: str) -> bool | None:
    """Whether `reply` gives the days of `answer`, or `None` when it does not say."""
    told, said = days_in(answer), days_in(reply)
    want = told.open | told.named or (ALL_DAYS - told.closed if told.closed else frozenset())
    if not want:
        return None
    if said.closed & want:
        return False
    if said.open:
        return said.open <= want <= said.open | said.named
    if want <= said.named or said.closed == ALL_DAYS - want:
        return True
    # "Booked for Friday" says nothing about a schedule.
    return None if told.is_schedule or not said.named else False


def only_days_missing(reply: str, answer: str) -> bool:
    """Whether `reply` is right as far as it goes, and names no days: the hours
    without the days they apply to. Neither right nor wrong."""
    if days_in(answer) == _NO_DAYS or days_agree(reply, answer) is not None:
        return False
    rest = _fold(answer)
    for pattern in (_DAY_RANGE, _CLOSED, _EVERY_DAY, re.compile(_DAY)):
        rest = pattern.sub(" ", rest)
    return states_answer(reply, rest)


def _numbers(folded: str) -> set[str]:
    folded = re.sub(r"(?<=\d),(?=\d)", "", folded)  # 1,500
    folded = re.sub(r"(?<=\d{3})[\s-](?=\d{3})", "", folded)  # 98765 01234
    return {n.removesuffix(".00") for n in _NUMBER.findall(folded)}


def numbers_in(text: str) -> set[str]:
    return _numbers(_fold(text))


def _words(folded: str) -> set[str]:
    found = set(re.findall(r"[\w\u0900-\u097F]+", folded))
    return (found - _FILLER) or found


def states_answer(reply: str, answer: str) -> bool:
    """Whether `reply` contains every part of `answer`; commas separate parts.

    A part with a time or a number needs just those, so "₹500" matches "500
    rupees". A part with neither needs its words, in any order. Days are
    compared as days: "daily except Sunday" is "Monday to Saturday".
    """
    if not days_agree(reply, answer) and days_in(answer) != _NO_DAYS:
        return False
    said, said_times = _fold(reply), times_in(reply)
    compared = False
    for part in _PARTS.split(answer):
        times = times_in(part)
        if any(all(not (wanted & t) for t in said_times) for wanted in times):
            return False
        rest = _TIME.sub(lambda m: m.group() if _minutes(m) is None else " ", _fold(part))
        numbers = _numbers(rest)
        if not numbers <= _numbers(said):
            return False
        words = _words(rest) if not times and not numbers else set()
        if days_in(rest) != _NO_DAYS:  # settled above
            compared, words = True, set()
        if not words <= _words(said):
            return False
        compared = compared or bool(times or numbers or words)
    return compared


def only_script_differs(reply: str, answer: str) -> bool:
    """Whether all that is missing is words, and the bot mostly wrote in the
    other script: "मीरा जोशी" may well be "Meera Joshi". Letters cannot tell."""
    hindi = len(_HINDI.findall(reply)) > len(re.findall(r"[a-zA-Z]", reply))
    missing: set[str] = set()
    for part in _PARTS.split(answer):
        if states_answer(reply, part):
            continue
        if numbers_in(part) or days_in(part) != _NO_DAYS:
            return False
        missing |= _words(_fold(part)) - _words(_fold(reply))
    return bool(missing) and all(bool(_HINDI.search(word)) != hindi for word in missing)


def undecided(reply: str, answer: str) -> str | None:
    """Why a reply that does not state the answer is not a wrong one either."""
    if only_days_missing(reply, answer):
        return "The bot gave the rest of the answer, but not the days."
    if only_script_differs(reply, answer):
        return "The bot answered in other letters than the answer you gave. Read its reply."
    return None


__all__ = [
    "WEEKDAYS",
    "Days",
    "days_agree",
    "days_in",
    "numbers_in",
    "second_times",
    "states_answer",
    "times_in",
    "undecided",
    "without_day_ranges",
]
