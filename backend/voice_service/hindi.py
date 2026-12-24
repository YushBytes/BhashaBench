"""Spoken Hindi as it would have been typed.

The Hindi listening model writes every number as a word and no punctuation:
"कल सुबह दस बजे". The scorer reads digits, sentences and question marks, so
they are put back here, before anything is judged.

shortcut: numbers said in English inside Hindi ("नाइन एट") stay as words, add
them when a real bot reads numbers that way.
"""

from __future__ import annotations

import re
import unicodedata

_NUMBERS = """
शून्य जीरो|एक|दो|तीन|चार|पाँच पाच|छह छ छः छे छै|सात|आठ|नौ|
दस|ग्यारह|बारह|तेरह|चौदह|पंद्रह पन्द्रह|सोलह|सत्रह|अठारह अट्ठारह|उन्नीस|
बीस|इक्कीस|बाईस बाइस|तेईस तेइस|चौबीस|पच्चीस|छब्बीस|सत्ताईस सत्ताइस|अट्ठाईस अट्ठाइस अठाईस|उनतीस उन्तीस|
तीस|इकतीस इकत्तीस|बत्तीस|तैंतीस|चौंतीस|पैंतीस|छत्तीस|सैंतीस|अड़तीस|उनतालीस उन्तालीस|
चालीस|इकतालीस|बयालीस|तैंतालीस|चौवालीस चवालीस|पैंतालीस|छियालीस|सैंतालीस|अड़तालीस|उनचास उन्चास|
पचास|इक्यावन|बावन|तिरपन तिरेपन|चौवन|पचपन|छप्पन|सत्तावन|अट्ठावन अठावन|उनसठ|
साठ|इकसठ|बासठ|तिरसठ तिरेसठ|चौंसठ|पैंसठ|छियासठ|सड़सठ|अड़सठ|उनहत्तर उनहतर|
सत्तर|इकहत्तर|बहत्तर|तिहत्तर|चौहत्तर|पचहत्तर|छिहत्तर|सतहत्तर|अठहत्तर|उन्यासी उनासी|
अस्सी|इक्यासी|बयासी|तिरासी|चौरासी|पचासी|छियासी|सत्तासी|अट्ठासी अठासी|नवासी|
नब्बे|इक्यानवे|बानवे|तिरानवे|चौरानवे|पचानवे पंचानवे|छियानवे|सत्तानवे|अट्ठानवे अठानवे|निन्यानवे
"""


def _key(word: str) -> str:
    """One spelling per word: no nukta, one nasal sign, no nasal after ा."""
    plain = unicodedata.normalize("NFD", word).replace("\u093c", "").replace("ँ", "ं")
    return plain.replace("ां", "ा")


_VALUE = {_key(w): n for n, words in enumerate(_NUMBERS.split("|")) for w in words.split()}
_WORD = {n: words.split()[0] for n, words in enumerate(_NUMBERS.split("|"))}
_TIMES = {_key(w): n for w, n in (("सौ", 100), ("हज़ार", 1000), ("लाख", 100_000))}
_PART = {_key(w): n for w, n in (("साढ़े", 0.5), ("सवा", 0.25), ("पौने", -0.25))}
_WHOLE = {_key(w): n for w, n in (("डेढ़", 1.5), ("ढाई", 2.5))}
_COUNTED = set(map(_key, ("रुपये", "दिन", "घंटे", "हफ़्ते", "महीने", "साल")))
_OCLOCK, _PAST = "बजे", {"बजकर", "बजके"}

_SPELLINGS = (
    (re.compile(r"(?<!\S)अप+[ॉो](?:इ|य)?ंटमेंट"), "अपॉइंटमेंट"),
    (re.compile(r"(?<!\S)आ[ऑर]*र्डर"), "ऑर्डर"),
    (re.compile(r"(?<!\S)र[ुू]प(?:ए|य|ये)(?!\S)"), "रुपये"),
    (re.compile(r"(?<!\S)बता(?:ईये|इये|इय|ईए)(?!\S)"), "बताइए"),
    (re.compile(r"(?<!\S)बु (?=हो|कर)"), "बुक "),
)
_ASKS = re.compile(
    r"(?<!कि )(?<!\S)(?:क्या|कब|कौन|किस|किसे|कितन[ाेी]|कहा[ँं]?|कैसे|क्यों)(?!\S)"
    r"|(?<!\S)(?:सही|ठीक) है (?:ना|न)$|(?:रहेगा|चलेगा) (?:ना|न)$"
    r"|(?<!\S)(?:और कुछ|कुछ और) चाहिए$|(?<!\S)आपको(?!\S).* चाहिए या(?!\S)"
    r"|(?<!\S)आप(?!\S).* (?:चाहेंगे|चाहेंगी)(?!\S)|(?:करू[ँं]?|दू[ँं])$"
)
_READ_BACK = re.compile(r"(?:\S+ ){3,}(?:सही|ठीक) है$")
_AGREES = re.compile(r"(?:जी|हा[ँं]?|बिल्कुल|बिलकुल|धन्यवाद|शुक्रिया)(?!\S)")
# "बुक हो गया है क्या मैं ...": said in one breath, but two sentences. Joined,
# the booking would sit inside a question and a wrong time would go unseen.
_NEW_QUESTION = re.compile(
    r"(?<!\S)(हैं?|गया|गई|दिया|दी|करेगी|करेंगे) (?=(?:क्या (?:मैं|आप|हम|कोई|और)|और कुछ)(?!\S))"
)


def _clock(hours: float) -> str:
    hour, minute = int(hours), round(hours % 1 * 60)
    return f"{hour}:{minute:02d}" if minute else str(hour)


def _amount(words: list[str], at: int) -> tuple[float, int, bool]:
    """The number starting at `at`, where it ends, and whether it was built up."""
    total, start, last = 0.0, at, 0
    while at < len(words):
        part, now = 0.0, at
        if words[now] in _PART:
            part, now = _PART[words[now]], now + 1
        word = words[now] if now < len(words) else ""
        if word in _WHOLE and not part:
            value, now = _WHOLE[word], now + 1
        elif word in _VALUE:
            value, now = _VALUE[word] + part, now + 1
        elif word in _TIMES:
            value = 1 + part
        else:
            break
        times = _TIMES.get(words[now], 0) if now < len(words) else 0
        # Each further part must be smaller: "एक हज़ार पाँच सौ" is 1500.
        if at > start and max(times, value) >= last:
            break
        total, at, last = total + value * (times or 1), now + bool(times), times
        if not times:
            break
    return total, at, at - start > 1


def _digits(text: str) -> str:
    spoken = text.split()
    words = [_key(w) for w in spoken]
    out: list[str] = []
    at = 0
    while at < len(words):
        run = at
        while run < len(words) and words[run] in _VALUE:
            run += 1
        if run - at >= 3 and not (run < len(words) and words[run] in _TIMES):
            # A phone or order number, said digit by digit or in pairs.
            out.append("".join(str(_VALUE[w]) for w in words[at:run]))
            at = run
            continue
        value, end, built = _amount(words, at)
        if end == at:
            out.append(spoken[at])
            at += 1
            continue
        following = words[end] if end < len(words) else ""
        minutes = _VALUE.get(following, 0)
        after = words[end + 1] if end + 1 < len(words) else ""
        if following in _PAST and after in _VALUE and words[end + 2 : end + 3] == [_key("मिनट")]:
            out += [f"{int(value)}:{_VALUE[after]:02d}", _OCLOCK]
            at = end + 3
        elif following == _OCLOCK or (value % 1 and value < 13 and following == "से"):
            out.append(_clock(value))
            at = end
        elif value <= 12 and 12 < minutes < 60 and after == _OCLOCK:
            out.append(f"{int(value)}:{minutes:02d}")
            at = end + 1
        elif value > 10 or built or (value > 1 and following in _COUNTED):
            out.append(f"{value:g}" if value < 1_000_000 else str(int(value)))
            at = end
        else:  # People type "चार लोग"; "एक" is also "a", and "दो" is also "give".
            out.append(_WORD.get(int(value), spoken[at]) if value % 1 == 0 else spoken[at])
            at = end
    return " ".join(out)


def as_written(text: str) -> str:
    """`text`, one spoken sentence per line, with digits and sentence ends."""
    for said, written in _SPELLINGS:
        text = said.sub(written, text)
    sentences = []
    for line in _NEW_QUESTION.sub(r"\1\n", text).splitlines():
        if not (sentence := _digits(line)):
            continue
        asks = _ASKS.search(sentence) or (
            _READ_BACK.match(sentence) and not _AGREES.match(sentence)
        )
        sentences.append(sentence + ("?" if asks else "।"))
    return " ".join(sentences)
