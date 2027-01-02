"""Every metric BhashaBench reports, defined once.

A metric that is not in this registry is not reported. Each definition says
what it measures, from which evidence, how it is computed, which direction is
better, what happens when the evidence is missing, and what it cannot tell
you - the API serves these verbatim (`GET /api/v1/evaluation/metrics`), so a
number on a report can always be traced to its definition.

There is deliberately **no composite score**. Task completion, phrase
compliance, error rates and latency measure different things on different
scales, and a weighted sum would let a fast bot that fails the task look
better than a slow one that succeeds. A run's verdict is a conjunction of
named pass/fail criteria instead, each with its own reasoning.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.evaluation.text import NORMALISATION_VERSION

EVALUATOR_VERSION = "bb-eval-8"
"""Bumped whenever a definition, a formula or a criterion changes, so two
evaluations are comparable only when their versions match.

bb-eval-7 -> bb-eval-8 compares weekdays in an expected answer: "Tuesday to
Sunday" no longer passes for "Monday to Saturday", and a reply that leaves the
days out is undetermined. A booking that names two times is undetermined too.
bb-eval-6 -> bb-eval-7 added `checks` for scenarios that declare them. Every
other scenario scores as before.
bb-eval-5 -> bb-eval-6 stopped failing a bot when we could not hear one of its
replies. A run that moves text scores as before.
bb-eval-4 -> bb-eval-5 added the `booking_saved` criterion for runs whose bot's
owner shows us the booking list. Every other run scores as before.
bb-eval-3 -> bb-eval-4 added the `expected_answer` criterion for scenarios that
ask one question. Every other scenario scores as before.
bb-eval-2 -> bb-eval-3 matched the scenario's phrases against the caller, whom
they are about, and took them out of the verdict.
bb-eval-1 -> bb-eval-2 added `script_mixing` and `wer_by_script` and put the
caller's utterances into the evidence (which changes its fingerprint). No
existing metric's formula changed."""


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    name: str
    title: str
    definition: str
    formula: str
    evidence: str
    normalisation: str
    better: str
    """`lower`, `higher`, `pass` for a boolean criterion, or `neither` for a
    descriptive measurement that is part of no verdict."""
    missing_data: str
    limitations: tuple[str, ...]
    unit: str

    def as_dict(self) -> dict[str, object]:
        out = asdict(self)
        out["limitations"] = list(self.limitations)
        return out


METRICS: tuple[MetricDefinition, ...] = (
    MetricDefinition(
        name="task_completion",
        title="Task completion",
        definition="Whether the caller achieved its scenario objective.",
        formula="1 if the run's outcome is goal_achieved, else 0.",
        evidence="The run's recorded outcome, which the caller's state machine sets.",
        normalisation="None.",
        better="pass",
        missing_data=(
            "Undetermined - not 0 - when the run is unfinished or ended for a reason "
            "that says nothing about the bot (provider_error, audio_validation_failed, "
            "external_bot_unavailable, cancelled, abandoned)."
        ),
        limitations=(
            "'Achieved' is the deterministic caller's judgement from keyword and "
            "digit signals in the bot's words, not a semantic understanding.",
        ),
        unit="boolean",
    ),
    MetricDefinition(
        name="expected_answer",
        title="Gave the expected answer",
        definition="Whether the bot's replies contain the answer its owner gave us.",
        formula="pass if every comma-separated part is found: its times and numbers, or its words.",
        evidence="Every bot reply, and the scenario's expected outcome.",
        normalisation="Case, width and digit script; clock times by the minute they mean.",
        better="pass",
        missing_data="Only for scenarios tagged `fact-question`; absent otherwise.",
        limitations=(
            "Numbers written as words are not read, and a reply that states the right "
            "answer beside a wrong one passes.",
        ),
        unit="boolean",
    ),
    MetricDefinition(
        name="booking_saved",
        title="Booking was saved",
        definition="Whether the booking the bot announced appeared in its owner's booking list.",
        formula="pass if a new entry has the caller's name, the wanted day and the wanted time.",
        evidence="The list read just before and just after the conversation; only the result "
        "of the comparison is kept.",
        normalisation="Dates and clock times by what they mean, in India's time zone.",
        better="pass",
        missing_data="Undetermined when the list could not be read; absent without a list.",
        limitations=(
            "Someone else's booking with the same details made in the same minute would pass.",
            "A name is matched by any one of its words. The phone number is not compared.",
        ),
        unit="boolean",
    ),
    MetricDefinition(
        name="checks",
        title="Checks of a test written for this bot",
        definition="How many of the scenario's own checks the bot's replies passed.",
        formula="Right answers and bookings are compared by rules. The others are one yes-or-no "
        "question each to a local language model, and a yes must point at the reply that "
        "shows it. One failed check fails the conversation.",
        evidence="The conversation's text, and the checks the bot's owner approved.",
        normalisation="None for the model; clock times and numbers by their value for rules.",
        better="pass",
        missing_data="Undetermined when the model could not answer or was unsure; absent for "
        "scenarios that declare no checks.",
        limitations=(
            "The model can be wrong. Its measured agreement with hand-written labels is in "
            "docs/evaluation/GENERATED_TESTS.md, and it comes from a small set.",
        ),
        unit="count",
    ),
    MetricDefinition(
        name="required_phrases",
        title="Caller said the required phrases",
        definition="Every phrase the scenario requires of the caller was said by the caller.",
        formula="pass if each normalised phrase is a substring of the normalised caller text.",
        evidence="Caller turns' text, which is exact in every mode.",
        normalisation=NORMALISATION_VERSION,
        better="pass",
        missing_data="Not evaluated when the scenario declares no required phrases.",
        limitations=(
            "Exact phrase match after normalisation: a paraphrase does not count.",
            "Describes the simulated caller, not the bot; never part of the verdict.",
        ),
        unit="boolean",
    ),
    MetricDefinition(
        name="forbidden_phrases",
        title="Caller avoided the forbidden phrases",
        definition="The caller said no phrase the scenario forbids it.",
        formula="pass if no normalised phrase is a substring of the normalised caller text.",
        evidence="Caller turns' text, which is exact in every mode.",
        normalisation=NORMALISATION_VERSION,
        better="pass",
        missing_data="Not evaluated when the scenario declares no forbidden phrases.",
        limitations=("Describes the simulated caller, not the bot; never part of the verdict.",),
        unit="boolean",
    ),
    MetricDefinition(
        name="expected_outcome_keyword_coverage",
        title="Expected-outcome keyword coverage",
        definition=(
            "The fraction of the scenario's expected outcomes whose content words all "
            "appear somewhere in the bot's turns."
        ),
        formula="covered outcomes / declared outcomes; content words are tokens of 3+ chars.",
        evidence="Bot turns' text and the scenario's expected_outcomes.",
        normalisation=NORMALISATION_VERSION,
        better="higher",
        missing_data="Not evaluated when the scenario declares no expected outcomes.",
        limitations=(
            "A keyword indicator, not a semantic judgement: it is fooled by a bot "
            "that mentions the words while saying something else, and misses a "
            "correct answer phrased differently. Never part of the verdict.",
            "Expected outcomes are usually written in English while the bot speaks "
            "the scenario's language, which this cannot bridge.",
        ),
        unit="ratio",
    ),
    MetricDefinition(
        name="wer",
        title="Word error rate",
        definition="Recognition errors in bot transcripts against reviewed references.",
        formula="(substitutions + deletions + insertions) / reference words.",
        evidence=(
            "Each bot turn's transcript and its reviewed reference transcript. Only "
            "turns with a reference are scored; the count of scored turns is reported."
        ),
        normalisation=NORMALISATION_VERSION,
        better="lower",
        missing_data="Null when no bot turn has a reviewed reference. Never estimated.",
        limitations=(
            "Number words versus numerals score as errors (no number normalisation).",
            "Text written in another script scores as fully wrong; nothing is transliterated.",
            "Pooled over turns: total errors / total reference words, not a mean of rates.",
        ),
        unit="ratio",
    ),
    MetricDefinition(
        name="cer",
        title="Character error rate",
        definition="Character-level recognition errors against reviewed references.",
        formula="(S + D + I) / reference grapheme clusters, spaces excluded.",
        evidence="As for WER.",
        normalisation=NORMALISATION_VERSION,
        better="lower",
        missing_data="Null when no bot turn has a reviewed reference.",
        limitations=(
            "Clusters are a base character and its combining marks; conjuncts are "
            "not merged into aksharas.",
        ),
        unit="ratio",
    ),
    MetricDefinition(
        name="bot_response_latency_ms",
        title="Bot response latency",
        definition="How long the bot took to answer each turn.",
        formula="p50, p90 and max over bot turns with a measured latency_ms.",
        evidence=(
            "latency_ms on each bot turn, measured with a monotonic clock around the "
            "bot request. Recorded by the http adapter; fixture and manual replies "
            "have none."
        ),
        normalisation="None.",
        better="lower",
        missing_data="Null when no bot turn carries a measured latency. Never estimated.",
        limitations=(
            "Measures the HTTP exchange from this process, network included; not "
            "time-to-first-audio, which needs streaming (Phase 9).",
            "Percentiles over few turns are unstable; the sample size is reported.",
        ),
        unit="milliseconds",
    ),
    MetricDefinition(
        name="transcription_failure_rate",
        title="Transcription failure rate",
        definition="The share of bot turns whose audio we could not transcribe.",
        formula="bot turns with a transcription_error / bot turns.",
        evidence="Bot turns' metadata in audio modes.",
        normalisation="None.",
        better="lower",
        missing_data="Not evaluated in text modes, which transcribe nothing.",
        limitations=("Our failure, not the bot's: never part of the bot's verdict.",),
        unit="ratio",
    ),
    MetricDefinition(
        name="script_mixing",
        title="Script switching (observable code-mixing)",
        definition=(
            "For the caller's and the bot's turns: how many turns switch writing "
            "system mid-utterance, how many switches there are, and words per script."
        ),
        formula=(
            "Each word takes the ISO 15924 script of most of its letters; consecutive "
            "words of one script form a segment; switches = segments - 1 per turn."
        ),
        evidence="Caller turn text and bot transcripts.",
        normalisation="None; words are whitespace-separated.",
        better="neither",
        missing_data="Zero turns when a side said nothing; never a guessed value.",
        limitations=(
            "Script is not language: Hindi and Marathi share Devanagari, and "
            "romanised Hindi is Latin, indistinguishable from English.",
            "A transcriber writing an English loanword in an Indic script hides the switch.",
            "Descriptive, not a score: it is part of no verdict.",
        ),
        unit="count",
    ),
    MetricDefinition(
        name="wer_by_script",
        title="Word error rate by script",
        definition=(
            "WER computed separately over the reference words written in each "
            "script, against the hypothesis words in the same script."
        ),
        formula=(
            "For each script in a turn's reference: WER(reference words in that "
            "script, transcript words in that script); errors and reference "
            "lengths pooled across scored turns."
        ),
        evidence="Reviewed reference transcripts and the bot transcripts they score.",
        normalisation="bb-norm-1, as for WER.",
        better="lower",
        missing_data="Null, with the reason, when no bot turn has a reference.",
        limitations=(
            "A word transcribed in the wrong script counts as a deletion in one "
            "script and an insertion in another.",
            "Inherits every limitation of script_mixing.",
        ),
        unit="ratio per script",
    ),
)

BY_NAME = {m.name: m for m in METRICS}

__all__ = ["BY_NAME", "EVALUATOR_VERSION", "METRICS", "MetricDefinition"]
