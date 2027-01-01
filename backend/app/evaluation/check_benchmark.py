"""How often the checks agree with a person: `python -m app.evaluation.check_benchmark`.

Reads `benchmarks/checks/held_out.yaml` (or `--cases labelled`, the set the
prompt was tuned on, whose score is flattering), asks the model on this machine every
question in it, and prints agreement with the hand-written labels. "Positive"
is a failure of the bot: precision is how often a reported failure is real,
recall how many real failures are reported. Unclear answers count as neither.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from app.analytics.stats import wilson
from app.caller.llm.clients.ollama import OllamaClient
from app.evaluation.checks import FAIL, LOOK, PASS, PROMPT_VERSION, UNCLEAR, run_checks
from app.evaluation.judge import JudgeTurn
from app.schemas.scenario_spec import Check

MADE_ON = date(2026, 12, 31)
CASES = Path(__file__).resolve().parents[3] / "benchmarks" / "checks"


@dataclass(frozen=True, slots=True)
class Question:
    """One labelled check of one conversation."""

    id: str
    language: str
    turns: tuple[JudgeTurn, ...]
    check: Check
    label: str
    facts: dict[str, str]
    """What the customer knew: a booking is judged against it."""


def load(name: str = "held_out") -> list[Question]:
    found = []
    for case in yaml.safe_load((CASES / f"{name}.yaml").read_text(encoding="utf-8")):
        turns = tuple(
            JudgeTurn(i, "caller" if "C" in said else "bot", next(iter(said.values())))
            for i, said in enumerate(case["chat"])
        )
        for kind, text, label in case["checks"]:
            found.append(
                Question(
                    case["id"],
                    case["language"],
                    turns,
                    Check(kind=kind, text=text),
                    label,
                    case.get("facts", {}),
                )
            )
    return found


def score(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """`pairs` are `(label, answer)`."""
    counts = Counter(pairs)
    right_fail, false_alarm = counts[FAIL, FAIL], counts[PASS, FAIL]
    missed = counts[FAIL, PASS]
    decided = [p for p in pairs if p[1] != UNCLEAR]
    right = sum(1 for label, answer in decided if label == answer)
    return {
        "questions": len(pairs),
        "decided": len(decided),
        "right": right,
        "agreement_95": asdict(wilson(right, len(decided))) if decided else None,
        "false_alarms": false_alarm,
        "missed_failures": missed,
        "unclear": len(pairs) - len(decided),
        "precision": round(right_fail / (right_fail + false_alarm), 3)
        if right_fail + false_alarm
        else None,
        "recall": round(right_fail / sum(1 for p in pairs if p[0] == FAIL), 3),
    }


async def _run(url: str, model: str, cases: str) -> None:
    client = OllamaClient(base_url=url, model=model, timeout_seconds=300)
    pairs = []
    try:
        for q in load(cases):
            # A contradiction that was not found leaves no result behind.
            found = await run_checks(client, [q.check], q.turns, facts=q.facts, today=MADE_ON)
            status, reason = (found[0].status, found[0].reason) if found else (PASS, "not seen")
            status = FAIL if status == LOOK else status
            pairs.append((q.label, status))
            if status != q.label:
                print(f"{q.id}: {q.check.kind.value} '{q.check.text}': a person says {q.label}, "
                      f"we say {status}: {reason}")  # fmt: skip
    finally:
        await client.close()
    print(
        json.dumps(
            {"cases": cases, "model": model, "prompt": PROMPT_VERSION, **score(pairs)}, indent=2
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:11434")
    parser.add_argument("--model", default="qwen3.5:4b")
    sets = sorted(path.stem for path in CASES.glob("*.yaml"))
    parser.add_argument("--cases", default="held_out", choices=sets)
    given = parser.parse_args()
    asyncio.run(_run(given.url, given.model, given.cases))
