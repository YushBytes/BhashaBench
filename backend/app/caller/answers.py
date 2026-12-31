"""Clock times in a reply, and whether a reply states an expected answer.

Deterministic, and only as clever as its patterns: digits, clock times and
words are compared. Numbers written as words ("five hundred") are not read, so
such a reply counts as not giving the number.
"""

from __future__ import annotations

import re
import unicodedata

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
    r"(?P<range>(?=\s*(?:[-\u2013\u2014]|to\b|से)\s*(?:शाम\s*|रात\s*)?\d{1,2}(?::\d{2})?\s*"
    r"(?:[ap]\.?m\b|बजे|baje\b)))?",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_TITLES = {"dr", "doctor", "mr", "mrs", "ms", "डॉ", "डॉक्टर"}
_FILLER = _TITLES | {"a", "an", "the", "to", "and", "is", "are", "at", "from", "on", "of"}
_FILLER |= {"से", "और", "तक", "है", "हैं"}


def _fold(text: str) -> str:
    """Case, width and digit script removed: int() reads any script's digits."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\d", lambda m: str(int(m.group())), folded)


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
    rupees". A part with neither needs its words, in any order.
    """
    said, said_times = _fold(reply), times_in(reply)
    compared = False
    for part in re.split(r",(?!\d)|[;\n]", answer):
        times = times_in(part)
        if any(all(not (wanted & t) for t in said_times) for wanted in times):
            return False
        rest = _TIME.sub(lambda m: m.group() if _minutes(m) is None else " ", _fold(part))
        numbers = _numbers(rest)
        if not numbers <= _numbers(said):
            return False
        words = _words(rest) if not times and not numbers else set()
        if not words <= _words(said):
            return False
        compared = compared or bool(times or numbers or words)
    return compared


__all__ = ["numbers_in", "states_answer", "times_in"]
