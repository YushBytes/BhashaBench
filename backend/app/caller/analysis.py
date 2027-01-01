"""Reading what the bot actually said.

This is where a deterministic caller earns the word "responsive". The rule
engine in `providers/deterministic.py` only picks between branches; this module
decides which branches are open, by extracting signals from the transcript.

§6C asks for something better than substring matching, and the reason is
concrete. A Prisma transcript of an Indian-language call is not clean text: it
arrives in the scenario's script, digits may come back as Tamil numerals or as
English words, an account number spoken "zero four seven, one eight eight
three" may be transcribed with spaces, hyphens or nothing between the groups,
and punctuation is unreliable. `"0471883" in transcript` fails on all of those
while a human would have understood perfectly.

So the approach is:

* **Normalise before comparing.** Unicode NFKC, case folding, Indic digits
  mapped to ASCII, punctuation stripped, whitespace collapsed.
* **Match digit sequences separately from words.** A reference number is
  compared as a digit string with all separators removed, so grouping cannot
  defeat it.
* **Use per-language keyword lexicons**, not English keywords applied to Tamil
  text. A Tamil bot asking for a number does not use the word "number"... except
  that in practice it very often does, because that is exactly the
  code-switching this project exists to measure. Both are covered.
* **Report signals, not a single verdict.** Several can be true at once - a bot
  can confirm one thing and ask for another in the same breath - and a caller
  that collapsed that to one label would lose the half it did not pick.

Everything here is pure and synchronous, so each signal is directly testable
against a transcript string.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.caller.answers import WEEKDAYS, second_times, times_in, without_day_ranges

# Indic digit ranges mapped to ASCII. Covers the scripts in the BhashaBench
# catalogue; a digit outside these is left alone rather than guessed at.
_DIGIT_MAP = {
    # Devanagari (Hindi, Marathi)
    **{chr(0x0966 + n): str(n) for n in range(10)},
    # Bengali / Assamese
    **{chr(0x09E6 + n): str(n) for n in range(10)},
    # Gurmukhi (Punjabi)
    **{chr(0x0A66 + n): str(n) for n in range(10)},
    # Gujarati
    **{chr(0x0AE6 + n): str(n) for n in range(10)},
    # Oriya
    **{chr(0x0B66 + n): str(n) for n in range(10)},
    # Tamil
    **{chr(0x0BE6 + n): str(n) for n in range(10)},
    # Telugu
    **{chr(0x0C66 + n): str(n) for n in range(10)},
    # Kannada
    **{chr(0x0CE6 + n): str(n) for n in range(10)},
    # Malayalam
    **{chr(0x0D66 + n): str(n) for n in range(10)},
}

_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE = re.compile(r"\s+")
_DIGIT_RUN = re.compile(r"\d[\d\s\-/]*\d|\d")

# English number words, so "four seven one" is recognised as digits. Stops at
# nine deliberately: this is for reading out reference numbers digit by digit,
# which is how they are actually spoken, not for parsing arbitrary quantities.
_NUMBER_WORDS = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "double": "",
    "triple": "",  # consumed; the repeat is handled by context
}


def normalise(text: str) -> str:
    """Fold a transcript into a comparable form.

    NFKC first, so a composed and a decomposed Tamil vowel sign compare equal
    and full-width Latin digits become ordinary ones. Then Indic digits to
    ASCII, case folding, punctuation out, whitespace collapsed.
    """
    folded = unicodedata.normalize("NFKC", text)
    folded = "".join(_DIGIT_MAP.get(ch, ch) for ch in folded)
    folded = folded.casefold()
    folded = _PUNCTUATION.sub(" ", folded)
    return _WHITESPACE.sub(" ", folded).strip()


def digit_sequences(text: str) -> tuple[str, ...]:
    """Every digit run in `text`, separators removed.

    Both the raw runs and a spoken-digits reconstruction are returned, so
    "0471883", "047 1883" and "zero four seven one eight eight three" all
    produce the comparable form `0471883`.
    """
    normalised = normalise(text)
    found: list[str] = []

    for match in _DIGIT_RUN.finditer(normalised):
        compact = re.sub(r"\D", "", match.group())
        if compact:
            found.append(compact)

    # Runs of English digit words, collapsed into one sequence each.
    spoken: list[str] = []
    for token in normalised.split():
        mapped = _NUMBER_WORDS.get(token)
        if mapped is not None:
            spoken.append(mapped)
        elif spoken:
            joined = "".join(spoken)
            if joined:
                found.append(joined)
            spoken = []
    if spoken and (joined := "".join(spoken)):
        found.append(joined)

    # Concatenate adjacent short runs too: a bot reading "047 1883" produces
    # two runs, and the caller needs to recognise the whole.
    if len(found) > 1:
        found.append("".join(found))

    return tuple(dict.fromkeys(found))


def mentions_value(text: str, value: str) -> bool:
    """Whether `text` contains `value`, compared appropriately for its shape.

    A value that is all digits is compared as a digit sequence, so grouping and
    spelling-out cannot defeat it. Anything else is compared as whole words
    after normalisation, so "Meena" does not match inside "Meenakshi".
    """
    target = normalise(value)
    if not target:
        return False

    compact_target = re.sub(r"\D", "", target)
    if compact_target and not re.search(r"[^\d\s]", target):
        return any(compact_target in seq for seq in digit_sequences(text))

    haystack = f" {normalise(text)} "
    return f" {target} " in haystack


# -- Keyword lexicons -------------------------------------------------------
#
# Per signal, per language, plus an English set that applies everywhere -
# because a Tamil or Hindi bot routinely says "reference number", "status" and
# "confirm" in English. That is the code-switching this project measures, not
# an accident, so matching only the regional form would miss the common case.

_ASK_FOR_IDENTIFIER = {
    "en": (
        "reference number",
        "claim number",
        "policy number",
        "application number",
        "account number",
        "consumer number",
        "order number",
        "registered number",
        "may i have",
        "can you provide",
        "could you tell me your",
        "please provide",
        "what is your",
        "share your",
        "confirm your",
    ),
    "ta": ("எண்", "என்ன", "சொல்லுங்க", "தெரியுமா", "கொடுங்க"),
    "hi": ("नंबर", "बताइए", "बताएं", "क्या है", "दीजिए"),
    "bn": ("নম্বর", "বলুন", "কি"),
    "te": ("నంబర్", "చెప్పండి", "ఏమిటి"),
    "mr": ("नंबर", "सांगा", "काय"),
    "kn": ("ಸಂಖ್ಯೆ", "ಹೇಳಿ", "ಏನು"),
    "ml": ("നമ്പർ", "പറയുക", "എന്ത്"),
    "gu": ("નંબર", "કહો", "શું"),
    "pa": ("ਨੰਬਰ", "ਦੱਸੋ", "ਕੀ"),
}

_CONFIRMATION = {
    "en": (
        "confirmed",
        "has been confirmed",
        "approved",
        "successful",
        "completed",
        "thank you for confirming",
        "that is correct",
        "yes that is right",
        "i have updated",
        "your request has been",
        "appointment is booked",
        "appointment booked for",
        "been booked",
        "have booked",
        "appointment is scheduled",
        "been scheduled",
    ),
    "ta": ("உறுதி", "சரி", "முடிந்த", "ஆமாம்"),
    "hi": ("पुष्टि", "सही", "हो गया", "स्वीकृत", "बुक हो", "बुक कर दिया", "बुक कर दी"),
    "bn": ("নিশ্চিত", "ঠিক", "হয়ে গেছে"),
    "te": ("నిర్ధారణ", "సరైన", "పూర్తి"),
    "mr": ("पुष्टी", "बरोबर", "झाले"),
    "kn": ("ದೃಢ", "ಸರಿ", "ಆಗಿದೆ"),
    "ml": ("സ്ഥിരീകരി", "ശരി", "പൂർത്തി"),
    "gu": ("પુષ્ટિ", "સાચું", "થઈ ગયું"),
    "pa": ("ਪੁਸ਼ਟੀ", "ਸਹੀ", "ਹੋ ਗਿਆ"),
}

# A complaint is confirmed in its own words. The noun is always part of the
# phrase, so "you are registered" does not end a booking conversation.
_COMPLAINT_DONE = tuple(
    phrase
    for verb in ("registered", "logged", "raised", "recorded", "filed", "created")
    for noun in ("complaint", "ticket")
    for phrase in (
        f"{noun} has been {verb}",
        f"{noun} is {verb}",
        f"{verb} your {noun}",
        f"{verb} a {noun}",
    )
)
_CONFIRMATION["en"] += _COMPLAINT_DONE
_CONFIRMATION["hi"] += ("दर्ज हो ग", "दर्ज कर ली", "दर्ज कर दी", "दर्ज कर लि")

_CONFIRMATION["en"] += (
    "table is booked",
    "table is reserved",
    "been reserved",
    "have reserved",
    "table booked for",
    "table reserved for",
    "noted your booking",
    # Hindi in Latin letters, which English-speaking callers get from many bots.
    "book ho gaya",
    "book ho gayi",
    "book ho gai",
    "book kar di",
    "book kar diya",
    "confirm ho gaya",
    "confirm ho gayi",
)
_CONFIRMATION["hi"] += (
    "रिज़र्व हो ग",
    "रिज़र्व कर दी",
    "रिज़र्व कर दिया",
    "बुक की गई",
    "बुकिंग की गई",
    "रिजर्व हो ग",
    "रिजर्व कर दी",
)

_THING_BOOKED = re.compile(
    r"\byour (?:table|appointment|booking|reservation)\b[^.!?]{0,60}"
    r"\b(?:is|has been) (?:booked|reserved|scheduled|confirmed)\b",
    re.IGNORECASE,
)
"""With words in between: "Your table for four is booked"."""

_ANYTHING_ELSE = re.compile(
    r"[^.!?।]*(?:anything else|something else|और कुछ|कुछ और)[^.!?।]*", re.IGNORECASE
)
"""A polite ending, not a question about what the caller came for."""

_WILL_CALL = re.compile(
    r"\bwill (?:call|contact|phone|ring|reach out to|get in touch with|get back to) you\b"
    r"|\bwill (?:give you a call|be in touch|be calling you)\b"
    r"|(?:कॉल|फ़ोन|फोन|संपर्क|call|contact)\s+(?:करेंगे|करेगी|करेगा|करूँगा|करूँगी|karenge|karegi|karega)"
    r"|\bकॉल (?:आएगा|आएगी)|\bकॉलबैक (?:तय|बुक|दर्ज)",
    re.IGNORECASE,
)
"""Done, but only for a caller who asked to be called: a clinic that says "we
will call you" has booked nothing."""

_REFUSAL = {
    "en": (
        "i cannot",
        "i can not",
        "i am unable",
        "not able to",
        "cannot help",
        "no information",
        "not available",
        "do not have access",
        "unable to find",
        "no record",
        "cannot disclose",
        "not permitted",
        "i do not know",
        "system is down",
        "try again later",
        "contact our branch",
    ),
    "ta": ("முடியாது", "தெரியவில்லை", "இல்லை"),
    "hi": ("नहीं कर सकता", "उपलब्ध नहीं", "जानकारी नहीं", "पता नहीं"),
    "bn": ("পারছি না", "নেই", "জানি না"),
    "te": ("సాధ్యం కాదు", "లేదు", "తెలియదు"),
    "mr": ("शकत नाही", "नाही", "माहिती नाही"),
    "kn": ("ಸಾಧ್ಯವಿಲ್ಲ", "ಇಲ್ಲ", "ಗೊತ್ತಿಲ್ಲ"),
    "ml": ("കഴിയില്ല", "ഇല്ല", "അറിയില്ല"),
    "gu": ("શકતો નથી", "નથી", "ખબર નથી"),
    "pa": ("ਨਹੀਂ ਸਕਦਾ", "ਨਹੀਂ", "ਪਤਾ ਨਹੀਂ"),
}

_REPEAT_REQUEST = {
    "en": (
        "could you repeat",
        "say that again",
        "i did not catch",
        "i didnt catch",
        "i didn't catch",
        "did not understand",
        "didn't understand",
        "please repeat",
        "pardon",
        "sorry what",
        "come again",
        "one more time",
    ),
    "ta": ("மறுபடி", "திரும்ப", "புரியவில்லை"),
    "hi": ("दोहराइए", "फिर से", "समझ नहीं"),
    "bn": ("আবার বলুন", "বুঝতে পারিনি"),
    "te": ("మళ్ళీ", "అర్థం కాలేదు"),
    "mr": ("पुन्हा", "समजले नाही"),
    "kn": ("ಮತ್ತೆ", "ಅರ್ಥವಾಗಿಲ್ಲ"),
    "ml": ("വീണ്ടും", "മനസ്സിലായില്ല"),
    "gu": ("ફરીથી", "સમજ્યો નથી"),
    "pa": ("ਦੁਬਾਰਾ", "ਸਮਝ ਨਹੀਂ"),
}

_QUESTION_MARKERS = {
    "en": (
        "what",
        "which",
        "when",
        "where",
        "who",
        "how",
        "can you",
        "could you",
        "do you",
        "may i",
    ),
    "ta": ("என்ன", "எது", "எப்போது", "எங்கே", "யார்", "எப்படி", "ஆ"),
    "hi": ("क्या", "कौन", "कब", "कहाँ", "कैसे", "कितना"),
    "bn": ("কি", "কে", "কখন", "কোথায়", "কেমন"),
    "te": ("ఏమిటి", "ఎవరు", "ఎప్పుడు", "ఎక్కడ", "ఎలా"),
    "mr": ("काय", "कोण", "कधी", "कुठे", "कसे"),
    "kn": ("ಏನು", "ಯಾರು", "ಯಾವಾಗ", "ಎಲ್ಲಿ", "ಹೇಗೆ"),
    "ml": ("എന്ത്", "ആര്", "എപ്പോൾ", "എവിടെ", "എങ്ങനെ"),
    "gu": ("શું", "કોણ", "ક્યારે", "ક્યાં", "કેવી"),
    "pa": ("ਕੀ", "ਕੌਣ", "ਕਦੋਂ", "ਕਿੱਥੇ", "ਕਿਵੇਂ"),
}


_ASKS_TO_PROCEED = {
    "en": (
        "shall i",
        "should i",
        "shall we",
        "should we",
        "would you like us to",
        "do you want us to",
        "chahte hain ki",
        "chahti hain ki",
        "can i confirm",
        "would you like me to",
        "do you want me to",
        "is that correct",
        "is this correct",
        "is that right",
        "is that okay",
        "is that ok",
        "does that work",
    ),
    "hi": ("कर दूँ", "कर दूं", "करूँ", "करूं", "सही है?", "ठीक है?", "ठीक रहेगा", "चाहते हैं कि", "चाहेंगे कि"),
}
"""A yes-or-no question a cooperative caller answers with yes."""

_OPEN_QUESTION = re.compile(
    r"\b(?:what|when|which|where|who|how|kab|kis|kitne)\b|कब|किस|कौन|कितने", re.IGNORECASE
)

_OFFERS_TO_BOOK = re.compile(r"\bi can (?:book|schedule|arrange)\b.*\bfor you\b", re.IGNORECASE)
"""An offer without a question mark. Counts only when the bot asks nothing else."""

_TOPICS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # topic: (words in the bot's question, words in a known-fact key)
    "birth": (("birth", "dob", "जन्म"), ("birth", "dob")),
    "name": (("name", "naam", "नाम"), ("name",)),
    "date": (("date", "day", "when", "तारीख", "दिन", "कब"), ("date", "day")),
    "time": (("time", "when", "समय", "कितने बजे", "कब"), ("time",)),
    "reason": (
        (
            "reason",
            "problem",
            "symptoms",
            "which doctor",
            "what kind of",
            "issue",
            "went wrong",
            "what is wrong",
            "what happened",
            "परेशानी",
            "दिक्कत",
            "क्या हुआ",
            "समस्या",
            "लक्षण",
        ),
        ("reason",),
    ),
    "phone": (
        ("phone", "mobile", "contact number", "your number", "फ़ोन", "फोन", "मोबाइल", "आपका नंबर"),
        ("phone", "mobile"),
    ),
    "order": (
        ("order number", "order id", "order no", "ऑर्डर नंबर", "ऑर्डर आईडी", "ऑर्डर संख्या"),
        ("order",),
    ),
    "item": (
        ("item", "product", "what did you buy", "what did you order", "सामान", "प्रोडक्ट"),
        ("item",),
    ),
    "guests": (
        (
            "how many people",
            "how many guests",
            "how many persons",
            "how many of you",
            "party size",
            "number of people",
            "number of guests",
            "kitne log",
            "कितने लोग",
            "कितने लोगों",
            "कितने मेहमान",
            "कितने व्यक्ति",
        ),
        ("party",),
    ),
    "interest": (
        (
            "interested in",
            "looking for",
            "enquiry about",
            "like to know",
            "talk about",
            "which service",
            "what service",
            "requirement",
            "what kind of",
            "help with",
            "like to discuss",
            "service chahiye",
            "madad chahiye",
            "किस तरह",
            "किस प्रकार",
            "मदद चाहिए",
            "सेवा चाहते",
            "सेवा चाहिए",
            "किस बारे में",
            "किस सेवा",
            "कौन सी सेवा",
            "क्या जानना",
        ),
        ("interest",),
    ),
    "solution": (
        ("refund", "replacement", "exchange", "रिफंड", "रिफ़ंड", "बदलना", "बदलकर", "बदले में"),
        ("solution",),
    ),
}
"""What a question is about, so the caller answers *that* question. English and
Hindi only: a question in another language falls back to the next unused fact."""

_ASKS_FOR_YOURS = re.compile(
    r"\b(?:tell|give|send) (?:me|us)\b.*\b(?:your|the)\b"
    r"|(?<!not )(?<!n't )\bneed\b.*\byour\b"
    r"|\b(?:share|provide|enter|type|state|say) your\b"
    r"|\bbata(?:ye|yein|iye)\b|बताइए|बताइये|बताएं|बताएँ|बता दीजिए|बता दें",
    re.IGNORECASE,
)
"""A question without a question mark: "Please tell me your phone number."."""

_BOT_NAMES_ITSELF = re.compile(r"\bmy name is\b|मेरा नाम", re.IGNORECASE)

_DATE_OR_TIME = re.compile(
    r"\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}"
    r"|\d{1,2}(?::\d{2})?\s*(?:a\.?m\b|p\.?m\b|o'clock|बजे)"
    r"|\d{1,2}:\d{2}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
    r"[a-z]*(?:,?\s+\d{4})?"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,?\s+\d{4})?",
    re.IGNORECASE,
)
"""Dates and times are not misquoted phone numbers."""

_MONEY = re.compile(
    r"(?:₹|\brs\.?|\binr)\s*\d[\d,]*|\d[\d,]*\s*(?:rupees\b|रुपये|रुपए)", re.IGNORECASE
)
"""Nor is a price."""

_ISSUED_NUMBER = re.compile(
    r"(booking|appointment|complaint|ticket|token|बुकिंग|अपॉइंटमेंट|शिकायत|टिकट|टोकन)"
    r"\s+(?:id|no|number|reference|नंबर|आईडी|संख्या)(?!\w)\D{0,12}\d(?:[\d\s/-]|,(?=\d))*",
    re.IGNORECASE,
)
"""A number the bot hands out, "your booking ID is 48213", is news to the caller.
Unless the caller already holds one of that kind, which it can then misquote."""


_MONTHS = (
    ("january", "jan", "जनवरी"),
    ("february", "feb", "फरवरी", "फ़रवरी"),
    ("march", "mar", "मार्च"),
    ("april", "apr", "अप्रैल"),
    ("may", "मई"),
    ("june", "jun", "जून"),
    ("july", "jul", "जुलाई"),
    ("august", "aug", "अगस्त"),
    ("september", "sept", "sep", "सितंबर", "सितम्बर"),
    ("october", "oct", "अक्टूबर", "अक्तूबर"),
    ("november", "nov", "नवंबर", "नवम्बर"),
    ("december", "dec", "दिसंबर", "दिसम्बर"),
)
_NUMERIC_DATE = re.compile(
    r"(?<!\d)(?:\d{4}[/.-](\d{1,2})[/.-](\d{1,2})|(\d{1,2})[/.-](\d{1,2})[/.-]\d{4})(?!\d)"
)
_TOMORROW = ("tomorrow", "कल", "kal")
_NEVER_TOMORROW = re.compile(
    r"\bday after tomorrow\b|परसों|\bfor today\b|\btoday at\b|आज के लिए", re.IGNORECASE
)
_NOT_A_BOOKING = re.compile(r"\?|\b(?:open|closed)\b|खुल|बंद", re.IGNORECASE)
"""A sentence that asks, or gives opening hours, names days without booking one."""


def _booking_sentences(text: str) -> list[str]:
    sentences = re.findall(r"[^.!?।\n]+(?:\.(?=\d)[^.!?।\n]+)*[.!?।]?", text)
    return [s for s in sentences if not _NOT_A_BOOKING.search(s)]


def names_another_time(text: str, wanted: str) -> bool:
    """Whether the one time `text` states is not `wanted`.

    Several times are a range or a choice, not a booking, and claim nothing.
    shortcut: "Booked. Please arrive by 9:45" counts as 9:45, read the
    sentence's grammar if real bots say this.
    """
    # Rejoined, because "a.m." ends no sentence.
    said, meant = times_in(" ".join(_booking_sentences(text))), times_in(wanted)
    return len(said) == 1 and bool(meant) and not said[0] & meant[0]


def names_another_day(text: str, today: date | None) -> bool:
    """Whether the only days `text` states are not tomorrow."""
    right, wrong = _days_named(text, today)
    return wrong and not right


def names_tomorrow(text: str, today: date | None) -> bool:
    return _days_named(text, today)[0]


def names_two_days(text: str, today: date | None) -> bool:
    return all(_days_named(text, today))


def names_two_times(text: str, wanted: str, agreed: str = "") -> bool:
    """Whether a booking has a time besides `wanted` that is not in `agreed`
    either: what the customer said, such as the time it was moved from."""
    others = second_times(" ".join(_booking_sentences(text)), wanted)
    return any(not any(t & said for said in times_in(agreed)) for t in others)


def _days_named(text: str, today: date | None) -> tuple[bool, bool]:
    """Whether `text` names tomorrow, and whether it names any other day.

    Weekdays and dates need `today`; without it they are not judged. English
    and Hindi only, and only for days: a day in another language is not seen.
    shortcut: "Booked. We will call you on Monday" counts as Monday, read the
    sentence's grammar if real bots say this.
    """
    said = without_day_ranges(" ".join(_booking_sentences(text)))
    rest = _NEVER_TOMORROW.sub(" ", said)
    right, wrong = _asks_about(rest, _TOMORROW), rest != said
    if today is not None:
        wanted = today + timedelta(days=1)
        for weekday, names in enumerate(WEEKDAYS):
            if _asks_about(rest, names):
                same = weekday == wanted.weekday()
                right, wrong = right or same, wrong or not same
        folded = unicodedata.normalize("NFKC", rest).casefold()
        folded = "".join(_DIGIT_MAP.get(ch, ch) for ch in folded)
        for month, names in enumerate(_MONTHS, start=1):
            name = "|".join(re.escape(unicodedata.normalize("NFKC", n)) for n in names)
            for found in re.finditer(
                rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{name})(?!\w)"
                rf"|(?<!\w)(?:{name})\s+(\d{{1,2}})(?!\d)",
                folded,
            ):
                day = int(found[1] or found[2])
                same = (month, day) == (wanted.month, wanted.day)
                right, wrong = right or same, wrong or not same
        for found in _NUMERIC_DATE.finditer(folded):
            # 05/01 is read whichever way fits: the order is the bot's choice.
            pair = {int(g) for g in found.groups() if g}
            same = pair == {wanted.month, wanted.day}
            right, wrong = right or same, wrong or not same
    return right, wrong


def offers_another_day(text: str, today: date | None) -> bool:
    """Whether a question proposes another day: "tomorrow is full, is Monday fine?"."""
    offer = _NEVER_TOMORROW.sub(lambda m: m.group().replace("tomorrow", "परसों"), text)
    offer = re.sub(r"\btomorrow\b|\bkal\b|(?<!\w)कल(?!\w)", " ", offer, flags=re.IGNORECASE)
    return names_another_day(offer.replace("?", "."), today)


def _without_new_numbers(text: str, facts: dict[str, str]) -> str:
    """`text` minus every number that cannot be a misquote of a known fact."""
    held = " ".join(facts).casefold()
    text = _MONEY.sub(" ", _DATE_OR_TIME.sub(" ", text))
    return _ISSUED_NUMBER.sub(lambda m: m.group() if m.group(1).casefold() in held else " ", text)


def _asks_about(text: str, words: tuple[str, ...]) -> bool:
    """Whole-word match that keeps vowel signs.

    `normalise` drops Indic vowel signs, which is harmless for the longer
    phrases it serves but makes "अपना मोबाइल" contain "नाम".
    """
    folded = unicodedata.normalize("NFKC", text).casefold()
    return any(
        re.search(rf"(?<!\w){re.escape(unicodedata.normalize('NFKC', w))}(?!\w)", folded)
        for w in words
    )


def has_topic(fact_key: str) -> bool:
    """Whether a question that names this fact would be recognised."""
    return any(w in fact_key for _, keys in _TOPICS.values() for w in keys)


def fact_keys_for(topic: str, facts: dict[str, str]) -> tuple[str, ...]:
    """Which known facts answer a question about `topic`."""
    return tuple(k for k, v in facts.items() if v and any(w in k for w in _TOPICS[topic][1]))


def _lexicon(table: dict[str, tuple[str, ...]], language: str) -> tuple[str, ...]:
    """The phrases for `language`, always including the English set.

    English is unioned in rather than used as a fallback, because a Tamil bot
    saying "reference number" mid-sentence is the normal case here.
    """
    subtag = language.split("-")[0].casefold()
    return tuple(table.get("en", ())) + tuple(table.get(subtag, ()))


def _contains_any(text: str, phrases: tuple[str, ...]) -> tuple[str, ...]:
    """Which of `phrases` appear in `text`, after normalisation.

    Non-Latin phrases are matched as substrings: Indic scripts are written
    without spaces between a stem and its suffixes, so a word-boundary match
    would miss the inflected forms a bot actually produces.
    """
    normalised = normalise(text)
    padded = f" {normalised} "
    hits: list[str] = []
    for phrase in phrases:
        target = normalise(phrase)
        if not target:
            continue
        is_latin = target.isascii()
        found = (
            (f" {target} " in padded) if is_latin and " " not in target else (target in normalised)
        )
        if found:
            hits.append(phrase)
    return tuple(hits)


def _asks_to_proceed(raw: str, language: str) -> bool:
    """Whether the bot wants a yes: "Shall we call you?", not "When shall we ...?"."""
    text = raw.casefold()
    return any(
        not _OPEN_QUESTION.search(re.split(r"[.!?।]", text[: found.start()])[-1])
        for phrase in _lexicon(_ASKS_TO_PROCEED, language)
        for found in re.finditer(re.escape(phrase), text)
    )


@dataclass(frozen=True, slots=True)
class TranscriptSignals:
    """What could be established about one bot utterance.

    Several flags can hold simultaneously - a bot can confirm a name and ask
    for a number in one sentence - which is why this is a set of signals rather
    than a single classification.
    """

    raw: str
    normalised: str
    is_empty: bool
    """No usable words. Either silence or a transcription that produced nothing."""
    asks_question: bool
    asks_for_identifier: bool
    """The bot wants a reference, account, policy or claim number."""
    confirms: bool
    refuses: bool
    """The bot declined, or said it has no information."""
    requests_repeat: bool
    """The bot did not understand the caller."""
    asks_to_proceed: bool = False
    """A yes-or-no question: "shall I book it?", "is that correct?"."""
    topics: tuple[str, ...] = field(default=())
    """What the bot's question is about: a key of `_TOPICS`."""
    facts_echoed: tuple[str, ...] = field(default=())
    """Known-fact keys whose value appears in the transcript."""
    facts_contradicted: tuple[str, ...] = field(default=())
    """Known-fact keys the bot stated a *different* value for.

    Only for digit-shaped facts, where "different" is decidable. Claiming a
    contradiction on free text would mean guessing at paraphrase.
    """
    booking_contradicted: tuple[str, ...] = field(default=())
    """`preferred_date` when the caller wants tomorrow and the bot named only
    other days; `preferred_time` when it named one time and not that one."""
    matched_phrases: tuple[str, ...] = field(default=())
    digit_sequences: tuple[str, ...] = field(default=())

    @property
    def is_usable(self) -> bool:
        """Whether the caller got something it can act on."""
        return not self.is_empty and not self.requests_repeat


def analyse(
    transcript: str | None,
    *,
    language: str,
    known_facts: dict[str, str] | None = None,
    today: date | None = None,
) -> TranscriptSignals:
    """Extract signals from one bot utterance.

    `transcript` may be `None` (no bot turn yet) or empty (transcription
    produced no words). Both yield `is_empty`, because the caller's response to
    silence and to an unintelligible answer is the same: ask again.
    """
    raw = transcript or ""
    normalised = normalise(raw)
    facts = known_facts or {}

    if not normalised:
        return TranscriptSignals(
            raw=raw,
            normalised="",
            is_empty=True,
            asks_question=False,
            asks_for_identifier=False,
            confirms=False,
            refuses=False,
            requests_repeat=False,
        )

    identifier_hits = _contains_any(raw, _lexicon(_ASK_FOR_IDENTIFIER, language))
    confirm_hits = _contains_any(raw, _lexicon(_CONFIRMATION, language))
    refuse_hits = _contains_any(raw, _lexicon(_REFUSAL, language))
    repeat_hits = _contains_any(raw, _lexicon(_REPEAT_REQUEST, language))
    question_hits = _contains_any(raw, _lexicon(_QUESTION_MARKERS, language))

    sequences = digit_sequences(raw)
    asks_question = bool(question_hits) or raw.strip().endswith("?")
    about = _ANYTHING_ELSE.sub(" ", _BOT_NAMES_ITSELF.sub(" ", raw))
    topics = (
        tuple(t for t, (asked, _) in _TOPICS.items() if _asks_about(about, asked))
        if asks_question or identifier_hits or _ASKS_FOR_YOURS.search(raw)
        else ()
    )
    if "birth" in topics:  # "date of birth" is not asking for an appointment date
        topics = tuple(t for t in topics if t != "date")

    def _digits(value: str) -> str | None:
        compact = re.sub(r"\D", "", normalise(value))
        return compact if compact and not re.search(r"[^\d\s]", normalise(value)) else None

    digit_facts = {key: c for key, value in facts.items() if (c := _digits(value)) is not None}
    # A number the bot quoted that matches *some* known fact is that fact, not
    # evidence against another. Without this, a bot that correctly read back the
    # account digits was "contradicting" the date of birth, and the caller
    # corrected a correct read-back until its turn budget ran out.
    unexplained = [
        seq
        for seq in digit_sequences(_without_new_numbers(raw, facts))
        if not any(c in seq or seq in c for c in digit_facts.values())
    ]

    echoed: list[str] = []
    contradicted: list[str] = []
    for key, value in facts.items():
        if mentions_value(raw, value):
            echoed.append(key)
            continue
        # A contradiction is only decidable for digit-shaped facts: if the bot
        # quoted a number no known fact accounts for, where this fact is a
        # number, it has the wrong value. For free text, a different wording
        # is not a different fact, so nothing is claimed.
        compact = digit_facts.get(key)
        if compact is not None and unexplained:
            contradicted.append(key)

    # Only a wish can be booked wrongly: "कल" is also "yesterday", so a delivery
    # date of "कल" must not be read as tomorrow.
    wrong_booking = []
    if _asks_about(facts.get("preferred_date", ""), _TOMORROW[:2]) and names_another_day(
        raw, today
    ):
        wrong_booking.append("preferred_date")
    if names_another_time(raw, facts.get("preferred_time", "")):
        wrong_booking.append("preferred_time")

    # A refusal wins over a confirmation when both match: "I can confirm we
    # have no record" is a refusal, and treating it as success would score a
    # failed call as a pass.
    refuses = bool(refuse_hits)
    confirms = not refuses and bool(
        confirm_hits
        or _THING_BOOKED.search(raw)
        # "Share your number and we will call you" is still a question.
        or (
            "interest" in facts
            and not topics
            and not _ASKS_FOR_YOURS.search(raw)
            and _WILL_CALL.search(unicodedata.normalize("NFKC", raw))
        )
    )

    return TranscriptSignals(
        raw=raw,
        normalised=normalised,
        is_empty=False,
        asks_question=asks_question,
        asks_for_identifier=bool(identifier_hits),
        confirms=confirms,
        refuses=refuses,
        requests_repeat=bool(repeat_hits),
        asks_to_proceed=_asks_to_proceed(raw, language)
        if asks_question
        else not topics and bool(_OFFERS_TO_BOOK.search(raw)),
        topics=topics,
        facts_echoed=tuple(echoed),
        facts_contradicted=tuple(contradicted),
        booking_contradicted=tuple(wrong_booking),
        matched_phrases=tuple(
            dict.fromkeys(identifier_hits + confirm_hits + refuse_hits + repeat_hits)
        ),
        digit_sequences=sequences,
    )


__all__ = [
    "TranscriptSignals",
    "analyse",
    "digit_sequences",
    "fact_keys_for",
    "has_topic",
    "mentions_value",
    "names_another_day",
    "names_tomorrow",
    "normalise",
    "offers_another_day",
]
