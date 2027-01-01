"""Decide the checks of a finished conversation and keep them with the run.

Runs before the evaluator, which reads `NAMESPACE` from the run's metadata and
stays a pure function of what is stored.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.caller.llm.errors import LlmError
from app.core.config import Settings
from app.evaluation.checks import run_checks, settle
from app.evaluation.judge import JudgeTurn
from app.generation.ask import problem_text
from app.models.test_run import TestRun
from app.pipeline.modes import OUR_FAULT_OUTCOMES, RunOutcome
from app.repositories import bot_tests as repo
from app.repositories import pipeline_runs as run_repo
from app.schemas.scenario_spec import ScenarioSpec
from app.services.opinion_service import client_for
from app.utils.timing import today_in_india

NAMESPACE = "check_results"
_NOTHING_TO_READ = {o.value for o in OUR_FAULT_OUTCOMES} | {RunOutcome.CANCELLED.value}


async def judge(session: Session, settings: Settings, run_id: uuid.UUID) -> None:
    """Commits. Does nothing for a scenario without checks. An AI that cannot
    be reached is recorded as such: the conversation is then not judged."""
    scenario = repo.scenarios_of(session, [run_id]).get(run_id)
    run = session.get(TestRun, run_id)
    if scenario is None or run is None or not (scenario.spec or {}).get("checks"):
        return
    outcome = run_repo.pipeline_metadata_of(run).get("outcome")
    if outcome in _NOTHING_TO_READ or NAMESPACE in (run.run_metadata or {}):
        return
    spec = ScenarioSpec.model_validate(scenario.spec)
    turns = [
        JudgeTurn(t.turn_index, t.speaker.value, t.content)
        for t in repo.turns_of(session, [run_id])[run_id]
        if t.content
    ]
    today = today_in_india()
    session.commit()  # hold no connection while the model thinks
    client = client_for(settings)
    try:
        found = await run_checks(
            client, spec.checks, turns, facts=dict(spec.known_facts), today=today
        )
        stored = {
            "model": client.capabilities.model,
            "results": [r.as_dict() for r in settle(found, outcome)],
        }
    except LlmError as exc:
        stored = {"problem": problem_text(exc)}
    finally:
        await client.close()
    session.refresh(run)
    run.run_metadata = {**run.run_metadata, NAMESPACE: stored}
    session.commit()


__all__ = ["NAMESPACE", "judge"]
