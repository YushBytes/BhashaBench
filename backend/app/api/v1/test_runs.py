"""HTTP surface for the end-to-end voice testing pipeline.

Thin, as every route module here is: build the engine from the request's
dependencies, call one method, shape the response. No `select()`, no business
rules, and no `HTTPException` - the handlers in `app/main.py` remain the single
place a domain failure becomes a status code.

**Access (Phase 14).** Every route authenticates the caller and checks their
role in the run's workspace before the handler runs (`app/api/access.py`):
reads need `viewer`, anything that drives a run needs `member`. A run in
another workspace answers 404, exactly like one that does not exist.

**Artefacts are served, carefully.** An earlier revision of this module listed
artefacts and refused to stream them, on the grounds that who may hear a
recorded conversation is an authorisation decision and there is no identity to
make it against. The reasoning still holds; what changed is that the inspector
this API exists to feed cannot work without playback, and refusing the route
did not create an authorisation model - it only moved the recording out of
reach of the one operator entitled to it.

So `GET /{run_id}/artifacts/{turn_index}/audio` streams a stored file under
three constraints, and all three are load-bearing:

- **No client string reaches the filesystem.** The artefact is addressed by
  run, turn index and variant; the stored reference is looked up in the run's
  own record, and `AudioArtefactStore` refuses anything resolving outside its
  root besides.
- **The route is off where it would be reachable.** Staging and production
  refuse unless `PIPELINE_SERVE_ARTEFACTS` is set, because this payload is a
  recording rather than a status field.
- **It is authorised.** Since Phase 14 the caller needs the `viewer` role in
  the run's workspace. The environment gate above stays as a second layer
  until Phase 10 adds signed, expiring URLs and a retention period.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Header, Path, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.access import Authenticated, RunAccess, RunAudioAccess
from app.api.deps import CurrentPrincipal, DbSession, PaginationParams, SettingsDep
from app.auth import signing
from app.auth.permissions import Permission
from app.caller.artefacts import AudioArtefactStore
from app.caller.errors import CallerError
from app.caller.orchestrator import ConversationOrchestrator
from app.caller.registry import build_provider as build_caller_provider
from app.caller.schemas import Speaker
from app.caller.service import CallerService
from app.core.config import Settings
from app.db.session import get_session_factory
from app.evaluation import scripts
from app.models.test_run import RunStatus, TestRun
from app.pipeline.bots.protocol import BotAdapter
from app.pipeline.bots.registry import (
    INTEGRATION_PREFIX,
    SCRIPTED_ADAPTER,
    adapter_unavailable_reason,
    available_adapters,
    build_adapter,
    describe_adapters,
    fixture_replies_from_path,
    fixture_text_replies_from_path,
)
from app.pipeline.concurrency import get_run_slots
from app.pipeline.degradation import NoiseProfile
from app.pipeline.engine import (
    MAX_BOT_AUDIO_BYTES,
    ArtefactRecord,
    RunConfig,
    RunEngine,
    RunReport,
)
from app.pipeline.errors import PipelineConfigurationError, RunCapacityExhaustedError
from app.pipeline.modes import (
    IMPLEMENTED_MODES,
    ExecutionMode,
    PipelineStatus,
    RunOutcome,
)
from app.pipeline.worker import run_worker
from app.repositories import caller_conversations as caller_repo
from app.repositories import pipeline_runs as pipeline_repo
from app.schemas.common import ErrorResponse
from app.schemas.pipeline import (
    ArtefactResponse,
    BotAdapterListResponse,
    BotAdapterResponse,
    BotAudioResponse,
    BotTextRequest,
    BotTextResponse,
    CreateRunRequest,
    RunArtefactsResponse,
    RunReportResponse,
    RunResponse,
    RunSummary,
    RunTurnResponse,
    RunTurnsResponse,
    ScriptSegmentResponse,
    StageEventResponse,
)
from app.schemas.suite import Page
from app.services import access_service, integration_service, retention_service
from app.services.errors import ConflictError, NotFoundError
from app.services.transcription_service import TranscriptionService
from app.speech.registry import build_provider as build_speech_provider
from app.speech.service import SpeechService
from app.transcription.errors import AudioTooLargeError
from app.transcription.registry import build_provider as build_transcription_provider
from app.utils.timing import utc_now

router = APIRouter(prefix="/test-runs", tags=["test-runs"])

EngineFactory = Callable[..., Iterator[RunEngine]]
"""`(bot adapter, caller, speaking speed)`, each `None` for the configured one."""


def get_engine_factory(settings: SettingsDep, session: DbSession) -> EngineFactory:
    """Return a factory that builds a run engine and tears it down.

    A factory taking the adapter name, because which bot adapter a run uses is
    chosen per request while everything else comes from settings. A generator,
    because the speech and transcription services own HTTP clients that have to
    be closed - the leak Phase 4 shipped once.
    """

    def build(
        adapter_name: str | None, caller_name: str | None = None, speed: float | None = None
    ) -> Iterator[RunEngine]:
        speech_provider = build_speech_provider(settings)
        transcription_provider = build_transcription_provider(settings)
        speech = SpeechService(speech_provider, settings=settings)
        transcription = TranscriptionService(transcription_provider, settings=settings)
        # Synthesis is forced on for the pipeline regardless of
        # `CALLER_SYNTHESISE_AUDIO`: a run that moves audio has nothing to send
        # without it, and the setting exists to stop Phase 6's *text*
        # conversations billing a provider per turn.
        caller = CallerService(
            build_caller_provider(settings, caller_name),
            settings=settings.model_copy(update={"caller_synthesise_audio": True}),
            speech=speech,
            speed=speed,
        )
        artefacts = AudioArtefactStore(blobs=settings.artefact_store_blobs())
        # A scripted run started through the API used to have no replies at
        # all, so it failed on turn 0 and `audio_fixture_test` was unusable
        # outside the tests, which inject their own adapter. An operator
        # supplies the fixture through `PIPELINE_FIXTURE_AUDIO_PATH`; unset,
        # this resolves to `None` and the previous behaviour is unchanged.
        #
        # Only the scripted adapter is offered replies: the manual adapter
        # refuses them, correctly, because its audio arrives later.
        resolved_adapter = (adapter_name or settings.pipeline_bot_adapter or "").strip().casefold()
        replies: tuple[bytes, ...] | None = None
        if resolved_adapter == SCRIPTED_ADAPTER and settings.pipeline_fixture_audio_path:
            replies = fixture_replies_from_path(
                settings.pipeline_fixture_audio_path,
                count=settings.caller_max_turns,
            )
        adapter: BotAdapter
        if resolved_adapter.startswith(INTEGRATION_PREFIX):
            # A connected bot: configured from its own row, not from settings.
            adapter = integration_service.adapter_for(
                session, settings, uuid.UUID(resolved_adapter[len(INTEGRATION_PREFIX) :])
            )
        else:
            adapter = build_adapter(
                resolved_adapter or settings.pipeline_bot_adapter,
                replies=replies,
                settings=settings,
            )
        # The scripted bot's side of an offline_simulation, as text. Only the
        # scripted adapter reads it; the manual adapter waits for /bot-text.
        text_replies: tuple[str, ...] | None = None
        if resolved_adapter == SCRIPTED_ADAPTER and settings.pipeline_fixture_bot_text_path:
            text_replies = fixture_text_replies_from_path(
                settings.pipeline_fixture_bot_text_path,
                count=settings.caller_max_turns,
            )
        orchestrator = ConversationOrchestrator(
            session=session,
            caller=caller,
            settings=settings,
            transcription=transcription,
            artefacts=artefacts,
        )
        try:
            yield RunEngine(
                session=session,
                orchestrator=orchestrator,
                settings=settings,
                bot_adapter=adapter,
                artefacts=artefacts,
                stt_provider=transcription_provider.capabilities.name,
                tts_provider=speech_provider.capabilities.name,
                # The process-wide limiter, not a per-request one. A limiter
                # built per request would count to one and enforce nothing,
                # which is exactly how PIPELINE_MAX_CONCURRENT_RUNS came to be
                # a documented number with no consumer.
                slots=get_run_slots(settings),
                bot_text_replies=text_replies,
            )
        finally:
            # Synchronous teardown cannot await an async close, and these
            # providers hold lazily-created clients that are never opened
            # unless a call is made. Dropping the references is this factory's
            # job; the speech and transcription routes close their own.
            del caller, speech, transcription, adapter

    return build


class BackgroundExecutor:
    """Runs one run to completion with its own session and engine.

    The request's session and engine are closed when the 202 is sent, so a
    background run builds both afresh. Tests replace this dependency with one
    bound to their rolled-back transaction.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session_factory = get_session_factory()

    async def execute(self, run_id: uuid.UUID) -> None:
        session = self.session_factory()
        try:
            run = pipeline_repo.get_run(session, run_id)
            meta = {} if run is None else pipeline_repo.pipeline_metadata_of(run)
            built = get_engine_factory(self.settings, session)(*engine_args(meta))
            engine = next(built)
            try:
                await engine.run_to_completion(run_id)
                session.commit()
            finally:
                built.close()
        finally:
            session.close()


def get_background_executor(settings: SettingsDep) -> BackgroundExecutor:
    return BackgroundExecutor(settings)


BackgroundExecutorDep = Annotated[BackgroundExecutor, Depends(get_background_executor)]


EngineFactoryDep = Annotated[EngineFactory, Depends(get_engine_factory)]


def _adapter_spec(meta: dict[str, object]) -> str | None:
    """What to ask the engine factory for, from a run's recorded metadata.

    A run that used a connected bot recorded `bot_integration`; its adapter is
    rebuilt from that integration's row (`integration:<id>`), never from the
    server's settings for the same protocol, which describe a different bot.
    """
    integration = meta.get("bot_integration")
    if isinstance(integration, dict) and integration.get("id"):
        return f"{INTEGRATION_PREFIX}{integration['id']}"
    name = meta.get("bot_adapter")
    return str(name) if name else None


def engine_args(meta: dict[str, Any]) -> tuple[str | None, str | None, float | None]:
    """An `EngineFactory`'s arguments, as the run recorded them when it was created."""
    return _adapter_spec(meta), meta.get("caller"), meta.get("caller_speed")


def get_engine(
    run_id: uuid.UUID, factory: EngineFactoryDep, session: DbSession
) -> Iterator[RunEngine]:
    """Provide an engine built with the adapter the run recorded at creation.

    For the routes that exchange audio with the bot (`/start`, `/bot-audio`).
    This used to build the *settings default* for every run, so a run created
    with `bot_adapter: "manual"` was executed by the scripted adapter and
    failed with its error - the API accepted, stored and reported a choice it
    then ignored. A recorded name that is no longer registered is refused
    with a message naming it, never silently swapped for the default.
    """
    # An unknown run gets the default engine, which raises the usual 404.
    run = pipeline_repo.get_run(session, run_id)
    recorded, *rest = engine_args(pipeline_repo.pipeline_metadata_of(run) if run else {})
    built = factory(recorded, *rest)
    # Only construction is wrapped. Exceptions from the route body are thrown
    # back into this generator at the `yield`, and an unrelated configuration
    # error there ("not waiting for audio") must not be relabelled as an
    # adapter failure.
    try:
        engine = next(built)
    except PipelineConfigurationError as exc:
        if recorded is None:
            raise
        raise PipelineConfigurationError(
            f"run {run_id} recorded the bot adapter '{recorded}', which cannot be built: {exc}"
        ) from exc
    try:
        yield engine
    finally:
        built.close()


def get_reading_engine(
    run_id: uuid.UUID, factory: EngineFactoryDep, session: DbSession
) -> Iterator[RunEngine]:
    """An engine for routes that never call the bot adapter.

    Reads and `/cancel` use the run's recorded adapter when it is still
    registered and the default otherwise: the adapter is never invoked on these
    paths, and a run whose adapter has since been removed must stay readable
    and cancellable rather than locking its own evidence away.
    """
    run = pipeline_repo.get_run(session, run_id)
    recorded = _adapter_spec(pipeline_repo.pipeline_metadata_of(run)) if run else None
    # A connected bot is never contacted on these paths, and it may have been
    # deleted or demoted since: such a run is read with the default adapter.
    usable = recorded if recorded in available_adapters() else None
    yield from factory(usable)


EngineDep = Annotated[RunEngine, Depends(get_engine)]
ReadingEngineDep = Annotated[RunEngine, Depends(get_reading_engine)]

_CAPACITY_ERROR: dict[int | str, dict[str, object]] = {
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Every concurrent-run slot is in use. The run was not "
        "started and keeps its current state, so retry it when a slot frees up.",
    },
}

_COMMON_ERRORS: dict[int | str, dict[str, object]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such run."},
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "The run has already finished.",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid request, or a configuration the engine cannot honour.",
    },
}


_RANGE_PREFIX = "bytes="


def _parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Parse a single byte range, or return None to send the whole file.

    Deliberately narrow: one range, `bytes=` only. Multipart ranges exist in
    the spec and no audio element asks for them, so supporting them would be
    untested code on a hot path. Anything unparseable is treated as "no range"
    rather than an error, which is what the RFC asks of a server that cannot
    honour a range unit.

    Returns:
        An inclusive `(start, end)` pair, or None for the whole file.

    Raises:
        ValueError: the range parsed but lies outside the file, which is a
            416 rather than a silent full-body response.
    """
    if not header or not header.startswith(_RANGE_PREFIX) or size <= 0:
        return None

    spec = header[len(_RANGE_PREFIX) :].strip()
    if "," in spec:
        return None

    first, _, last = spec.partition("-")
    try:
        if not first:
            # A suffix range: the final N bytes.
            length = int(last)
            if length <= 0:
                return None
            return max(0, size - length), size - 1
        start = int(first)
        end = int(last) if last else size - 1
    except ValueError:
        return None

    if start > end or start >= size:
        raise ValueError("range outside the artefact")
    return start, min(end, size - 1)


def _audio_response(payload: bytes, content_type: str, range_header: str | None) -> Response:
    """Return the audio whole, or the one range the client asked for."""
    size = len(payload)
    common = {
        "Accept-Ranges": "bytes",
        # A stored artefact never changes: the reference is derived from the
        # conversation, turn and variant, and the engine writes it once.
        "Cache-Control": "private, max-age=3600",
    }

    try:
        window = _parse_range(range_header, size)
    except ValueError:
        return Response(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            headers={**common, "Content-Range": f"bytes */{size}"},
        )

    if window is None:
        return Response(content=payload, media_type=content_type, headers=common)

    start, end = window
    return Response(
        content=payload[start : end + 1],
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=content_type,
        headers={**common, "Content-Range": f"bytes {start}-{end}/{size}"},
    )


def _artefact(record: ArtefactRecord) -> ArtefactResponse:
    return ArtefactResponse(**record.as_dict())


def _summary(run: TestRun, turn_counts: dict[str, int]) -> RunSummary:
    """Build a listing row from the run and its stored pipeline metadata.

    Reads only what was persisted. Where metadata is absent the field stays
    null rather than acquiring a default that would read as a measurement -
    a run with no recorded mode is not an `offline_simulation`, it is a run
    whose mode we did not store.
    """
    meta = pipeline_repo.pipeline_metadata_of(run)

    duration: float | None = None
    if run.started_at is not None and run.finished_at is not None:
        duration = (run.finished_at - run.started_at).total_seconds()

    outcome = meta.get("outcome")
    return RunSummary(
        run_id=run.id,
        suite_id=run.suite_id,
        scenario_name=str(meta.get("scenario_name") or ""),
        language=str(meta.get("language") or ""),
        mode=ExecutionMode(meta.get("mode", ExecutionMode.OFFLINE_SIMULATION.value)),
        status=PipelineStatus(meta.get("status", PipelineStatus.CREATED.value)),
        outcome=RunOutcome(outcome) if outcome else None,
        noise_profile=meta.get("noise_profile"),
        bot_adapter=meta.get("bot_adapter"),
        bot_audio_externally_received=bool(meta.get("bot_audio_externally_received", False)),
        bot_exchange=meta.get("bot_exchange"),
        bot_text_externally_received=(
            meta.get("mode") == ExecutionMode.TEXT_BOT_TEST.value
            and int(meta.get("bot_text_replies_received", 0)) > 0
        ),
        uses_language_model=bool(meta.get("uses_language_model", False)),
        caller_phrase_review=meta.get("caller_phrase_review"),
        bot_integration=meta.get("bot_integration"),
        caller_turns=turn_counts.get(Speaker.CALLER.value, 0),
        bot_turns=turn_counts.get(Speaker.BOT.value, 0),
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        duration_seconds=duration,
        error=run.error_message,
    )


def _run(report: RunReport) -> RunResponse:
    return RunResponse(
        run_id=report.run_id,
        suite_id=report.suite_id,
        conversation_id=report.conversation_id,
        scenario_name=report.scenario_name,
        language=report.language,
        mode=report.mode,
        status=report.status,
        outcome=report.outcome,
        caller_provider=report.caller_provider,
        uses_language_model=report.uses_language_model,
        caller_phrase_review=report.caller_phrase_review,
        bot_integration=report.bot_integration,
        stt_provider=report.stt_provider,
        tts_provider=report.tts_provider,
        bot_adapter=report.bot_adapter,
        bot_audio_externally_received=report.bot_audio_externally_received,
        bot_exchange=report.bot_exchange,
        bot_text_externally_received=report.bot_text_externally_received,
        bot_text_replies_received=report.bot_text_replies_received,
        bot_session_id=report.bot_session_id,
        bot_greeting=report.bot_greeting,
        noise_profile=report.noise_profile,
        scenario_noise_profile=report.scenario_noise_profile,
        degradation_seed=report.degradation_seed,
        caller_turns=report.caller_turns,
        bot_turns=report.bot_turns,
        bot_transcripts_succeeded=report.bot_transcripts_succeeded,
        bot_transcripts_failed=report.bot_transcripts_failed,
        turn_budget=report.turn_budget,
        caller_state=report.caller_state,
        termination_reason=report.termination_reason,
        goal_achieved=report.goal_achieved,
        total_audio_seconds=report.total_audio_seconds,
        settings_not_enforced=report.settings_not_enforced,
        degradation_requested=report.degradation_requested,
        accent=report.accent,
        caller_barge_in_after_ms=report.caller_barge_in_after_ms,
        awaiting_bot_text_for_turn=report.awaiting_bot_text_for_turn,
        awaiting_bot_audio_for_turn=report.awaiting_bot_audio_for_turn,
        started_at=report.started_at,
        finished_at=report.finished_at,
        error=report.error,
    )


@router.get(
    "",
    response_model=Page[RunSummary],
    summary="List test runs",
    description=(
        "Newest first. Every field is read from the run row or the pipeline "
        "metadata it stored; nothing is derived to fill a column.\n\n"
        "**Only runs the pipeline created are listed.** A `TestRun` is also "
        "the parent of a Phase 6 caller conversation, and those record no "
        "pipeline metadata - listing them would produce rows whose detail "
        "view is empty. They remain addressable through the caller API.\n\n"
        "`duration_seconds` is null until a run has both a start and a finish: "
        "an elapsed-so-far figure in a duration column would be read as one."
    ),
)
def list_runs(
    session: DbSession,
    principal: CurrentPrincipal,
    page: PaginationParams,
    suite_id: Annotated[uuid.UUID | None, Query(description="Only runs in this suite.")] = None,
    status_filter: Annotated[
        RunStatus | None,
        Query(alias="status", description="Persisted run status."),
    ] = None,
    mode: Annotated[ExecutionMode | None, Query(description="Execution mode.")] = None,
    language: Annotated[
        str | None, Query(max_length=35, description="BhashaBench language tag.")
    ] = None,
    outcome: Annotated[RunOutcome | None, Query(description="Recorded outcome.")] = None,
    scenario: Annotated[
        str | None,
        Query(max_length=200, description="Case-insensitive match on the scenario name."),
    ] = None,
) -> Page[RunSummary]:
    """A filtered page of runs, with the totals a pager needs."""
    if suite_id is not None:
        access_service.require_suite(session, principal, suite_id, Permission.VIEW)
    filters = {
        "project_ids": access_service.visible_project_ids(session, principal),
        "suite_id": suite_id,
        "status": status_filter,
        "mode": None if mode is None else mode.value,
        "language": language,
        "outcome": None if outcome is None else outcome.value,
        "scenario_contains": scenario,
    }
    runs = pipeline_repo.search_runs(session, limit=page.limit, offset=page.offset, **filters)
    counts = pipeline_repo.turn_counts_for_runs(session, [run.id for run in runs])
    return Page[RunSummary](
        items=[_summary(run, counts.get(run.id, {})) for run in runs],
        total=pipeline_repo.count_runs(session, **filters),
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=RunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a test run",
    description=(
        "Opens a run and its conversation without executing anything. The run "
        "is `created`; POST to `/start` to execute it.\n\n"
        "`mode` is the honesty control: `offline_simulation` moves no audio, "
        "`audio_fixture_test` runs every stage with the bot's replies read from "
        "fixtures, `external_bot_test` waits for an operator to supply the "
        "bot's audio, and `text_bot_test` exchanges text with an external bot "
        "over the http adapter - no audio. `telephony_test` is refused - no "
        "telephony exists."
    ),
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "No such scenario.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "An unimplemented mode, an unknown adapter, or a "
            "scenario in a language the caller has no phrase table for.",
        },
    },
)
def create_run(
    payload: CreateRunRequest,
    factory: EngineFactoryDep,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> RunResponse:
    """Open a run for one scenario."""
    access_service.require_run_target(session, principal, payload.suite_id, payload.scenario_id)
    integration = (
        None
        if payload.bot_integration_id is None
        else integration_service.for_new_run(
            session,
            principal,
            settings,
            payload.bot_integration_id,
            payload.suite_id,
            payload.bot_adapter,
        )
    )
    engine_iter = factory(
        payload.bot_adapter
        if integration is None
        else f"{INTEGRATION_PREFIX}{integration.integration_id}"
    )
    engine = next(engine_iter)
    try:
        run = engine.create(
            suite_id=payload.suite_id,
            scenario_id=payload.scenario_id,
            config=RunConfig(
                mode=payload.mode,
                noise_profile=payload.noise_profile or NoiseProfile.CLEAN,
                seed=payload.seed,
                bot_adapter=(
                    integration.protocol if integration else payload.bot_adapter or "scripted"
                ),
                max_turns=payload.max_turns,
                degrade_caller_audio=payload.degrade_caller_audio,
                caller_barge_in_after_ms=payload.caller_barge_in_after_ms,
                audio_overrides=(
                    payload.audio_conditions.model_dump(exclude_none=True)
                    if payload.audio_conditions is not None
                    else None
                ),
            ),
        )
        if integration is not None:
            meta = pipeline_repo.pipeline_metadata_of(run)
            meta["bot_integration"] = integration.as_metadata()
            pipeline_repo.update_pipeline_metadata(session, run, meta)
        session.commit()
        return _run(engine.report(run.id))
    finally:
        # Drain the generator so its `finally` runs, as a `yield` dependency's
        # teardown would.
        for _ in engine_iter:  # pragma: no cover - single-yield generator
            pass


@router.post(
    "/{run_id}/start",
    response_model=RunResponse,
    summary="Execute a run",
    description=(
        "Runs turns until the run reaches a terminal state, or until it needs "
        "audio that has to come from outside. A run left `running` with "
        "`awaiting_bot_audio_for_turn` set is healthy and waiting, not failed: "
        "submit the bot's reply to `/bot-audio` to continue it.\n\n"
        "At most `PIPELINE_MAX_CONCURRENT_RUNS` runs execute at once. Beyond "
        "that this answers **503** immediately rather than queueing: a request "
        "waiting behind an unbounded line has no bound on its own latency, and "
        "the client cannot tell a slow run from a stuck one. The run is "
        "untouched - not started, not failed - so retrying is safe."
    ),
    responses=_COMMON_ERRORS | _CAPACITY_ERROR,
    dependencies=[RunAccess.EDIT],
)
async def start_run(
    run_id: uuid.UUID,
    engine: EngineDep,
    session: DbSession,
    settings: SettingsDep,
    executor: BackgroundExecutorDep,
    response: Response,
    background: Annotated[
        bool,
        Query(
            description=(
                "Answer 202 at once and execute on the server, so the run outlives this "
                "request; poll `GET /test-runs/{id}`. Admission is decided before the 202."
            )
        ),
    ] = False,
) -> RunResponse:
    """Execute a run to its terminal state, or to its next wait."""
    if not background:
        report = await engine.run_to_completion(run_id)
        session.commit()
        return _run(report)
    worker = run_worker()
    if worker.running(run_id):
        raise ConflictError(f"run {run_id} is already executing in the background")
    engine._load_active(run_id)  # refuse a finished or unknown run before answering
    if get_run_slots(settings).available < 1:
        slots = get_run_slots(settings)
        raise RunCapacityExhaustedError(
            "no run slot is free; retry later (the run is untouched)",
            limit=slots.limit,
            in_use=slots.in_use,
            run_id=str(run_id),
        )
    worker.submit(run_id, lambda: executor.execute(run_id), executor.session_factory)
    response.status_code = status.HTTP_202_ACCEPTED
    return _run(engine.report(run_id))


@router.post(
    "/{run_id}/bot-audio",
    response_model=BotAudioResponse,
    summary="Supply the bot's reply as audio",
    description=(
        "The external-bot path. The run stored the caller's audio and paused; "
        "play that artefact to the bot under test, record the answer and post "
        "it here. The audio is validated, transcribed through the configured "
        "provider, and the run continues.\n\n"
        "Audio supplied here is recorded as externally obtained, because "
        "posting it asserts that it came from the bot under test. The pipeline "
        "cannot verify that claim and does not pretend to."
    ),
    responses=_COMMON_ERRORS
    | {
        status.HTTP_413_CONTENT_TOO_LARGE: {
            "model": ErrorResponse,
            "description": "The audio exceeds the upload limit.",
        },
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {
            "model": ErrorResponse,
            "description": "The audio is in a container that cannot be decoded.",
        },
    },
    dependencies=[RunAccess.EDIT],
)
async def submit_bot_audio(
    run_id: uuid.UUID,
    engine: EngineDep,
    session: DbSession,
    audio: Annotated[UploadFile, File(description="The bot's reply as audio.")],
) -> BotAudioResponse:
    """Accept the bot's reply and carry the run on."""
    # Capped read: `UploadFile` spools to a temporary file, so an unbounded
    # read lets one request write arbitrarily much to disk before any size
    # check could run.
    payload = await audio.read(MAX_BOT_AUDIO_BYTES + 1)
    if len(payload) > MAX_BOT_AUDIO_BYTES:
        raise AudioTooLargeError(f"the bot audio exceeds the {MAX_BOT_AUDIO_BYTES} byte limit")

    before = engine.report(run_id)
    awaiting = before.awaiting_bot_audio_for_turn
    report = await engine.supply_bot_audio(
        run_id, audio=payload, content_type=audio.content_type or "audio/wav"
    )
    session.commit()
    return BotAudioResponse(
        run=_run(report),
        accepted_bytes=len(payload),
        turn_index=awaiting if awaiting is not None else 0,
    )


@router.post(
    "/{run_id}/bot-text",
    response_model=BotTextResponse,
    summary="Supply the bot's reply as text (offline simulation)",
    description=(
        "The manual path for `offline_simulation`, which moves no audio. A run "
        "created with `bot_adapter: manual` pauses after each caller turn with "
        "`awaiting_bot_text_for_turn` set; post what the bot said here and the "
        "run continues to its next pause or its end. An empty string records "
        "that the bot said nothing.\n\n"
        "A run using the scripted adapter takes its text replies from "
        "`PIPELINE_FIXTURE_BOT_TEXT_PATH` instead and never pauses here."
    ),
    responses=_COMMON_ERRORS,
    dependencies=[RunAccess.EDIT],
)
async def submit_bot_text(
    run_id: uuid.UUID,
    payload: BotTextRequest,
    engine: EngineDep,
    session: DbSession,
) -> BotTextResponse:
    """Accept the bot's reply as text and carry the offline run on."""
    before = engine.report(run_id)
    awaiting = before.awaiting_bot_text_for_turn
    report = await engine.supply_bot_text(run_id, text=payload.text)
    session.commit()
    return BotTextResponse(
        run=_run(report),
        turn_index=awaiting if awaiting is not None else 0,
    )


@router.post(
    "/{run_id}/cancel",
    response_model=RunResponse,
    summary="Cancel a run",
    description=(
        "Records the outcome as `cancelled`, never `failed`: an operator "
        "stopping a run is not a finding about the bot, and scoring it as one "
        "would punish the bot for the operator's decision."
    ),
    responses=_COMMON_ERRORS,
    dependencies=[RunAccess.EDIT],
)
def cancel_run(run_id: uuid.UUID, engine: ReadingEngineDep, session: DbSession) -> RunResponse:
    """Stop a run from outside."""
    engine.cancel(run_id)
    session.commit()
    return _run(engine.report(run_id))


@router.get(
    "/{run_id}",
    response_model=RunResponse,
    summary="Read a run's state",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such run."}},
    dependencies=[RunAccess.VIEW],
)
def read_run(run_id: uuid.UUID, engine: ReadingEngineDep) -> RunResponse:
    """A run's current state and, once finished, its outcome."""
    return _run(engine.report(run_id))


@router.get(
    "/{run_id}/turns",
    response_model=RunTurnsResponse,
    summary="Read a run's conversation",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such run."}},
    dependencies=[RunAccess.VIEW],
)
def read_turns(run_id: uuid.UUID, engine: ReadingEngineDep, session: DbSession) -> RunTurnsResponse:
    """Every utterance of the run's conversation, in order."""
    report = engine.report(run_id)
    turns: list[RunTurnResponse] = []
    if report.conversation_id is not None:
        for turn in caller_repo.list_turns(session, report.conversation_id):
            metadata = turn.turn_metadata or {}
            audio = metadata.get("audio") or {}
            turns.append(
                RunTurnResponse(
                    index=turn.turn_index,
                    speaker=turn.speaker.value,
                    text=turn.content,
                    intent=metadata.get("intent"),
                    state_before=metadata.get("state_before"),
                    state_after=metadata.get("state_after"),
                    rule_ids=list(metadata.get("rule_ids", [])),
                    audio_reference=audio.get("reference"),
                    transcription_error=metadata.get("transcription_error"),
                    synthesis_error=metadata.get("synthesis_error"),
                    uses_language_model=metadata.get("uses_language_model"),
                    generation=metadata.get("generation"),
                    script_segments=[
                        ScriptSegmentResponse(script=s.script, words=s.words, text=s.text)
                        for s in scripts.segments(turn.content or "")
                    ],
                )
            )
    return RunTurnsResponse(run_id=run_id, turns=turns)


@router.get(
    "/{run_id}/artifacts",
    response_model=RunArtefactsResponse,
    summary="List a run's audio artefacts",
    description=(
        "References and measured metadata. The bytes themselves come from "
        "`GET /{run_id}/artifacts/{turn_index}/audio`, which addresses an "
        "artefact by turn and variant rather than by the reference printed "
        "here.\n\n"
        "A degraded artefact names the original it came from, so the pair can "
        "be compared after the fact."
    ),
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such run."}},
    dependencies=[RunAccess.VIEW],
)
def read_artefacts(run_id: uuid.UUID, engine: ReadingEngineDep) -> RunArtefactsResponse:
    """Every audio artefact the run produced."""
    report = engine.report(run_id)
    return RunArtefactsResponse(
        run_id=run_id,
        artefacts=[_artefact(record) for record in report.artefacts],
        total_audio_seconds=report.total_audio_seconds,
    )


@router.get(
    "/{run_id}/artifacts/{turn_index}/audio",
    summary="Stream one stored audio artefact",
    description=(
        "Returns the **binary audio** of a single artefact, so a conversation "
        "can be listened to rather than only read about.\n\n"
        "**The reference never comes from the client.** The artefact is "
        "addressed by run, turn index and variant; the server looks the "
        "stored reference up in the run's own record and resolves it under "
        "the storage root. There is no request field a path could travel in, "
        "and the store refuses anything resolving outside its root regardless."
        "\n\n"
        "**Access:** the `viewer` role in the run's workspace; a run elsewhere "
        "is 404. Because the payload is a recording of a conversation, the "
        "route is additionally switched off in staging and production unless "
        "`PIPELINE_SERVE_ARTEFACTS` is set, until signed expiring URLs and a "
        "retention period exist (Phase 10).\n\n"
        "Supports a single `Range` header so a player can seek."
    ),
    response_class=Response,
    responses={
        status.HTTP_200_OK: {
            "description": "The stored audio.",
            "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
        },
        status.HTTP_206_PARTIAL_CONTENT: {"description": "The requested byte range."},
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "This environment does not serve stored audio.",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "No such run, or no artefact for that turn and variant.",
        },
        status.HTTP_416_RANGE_NOT_SATISFIABLE: {
            "description": "The requested range lies outside the file."
        },
    },
    dependencies=[RunAudioAccess],
)
def read_artefact_audio(
    run_id: uuid.UUID,
    turn_index: Annotated[int, Path(ge=0, description="Turn the audio belongs to.")],
    engine: ReadingEngineDep,
    settings: SettingsDep,
    variant: Annotated[
        Literal["original", "degraded"] | None,
        Query(
            description=(
                "Which version of a degraded turn's audio. Omit for a turn stored without variants."
            )
        ),
    ] = None,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> Response:
    """Stream one artefact's bytes, resolved from the run's own record."""

    report = engine.report(run_id)
    record = next(
        (
            candidate
            for candidate in report.artefacts
            if candidate.turn_index == turn_index and candidate.variant == variant
        ),
        None,
    )
    if record is None:
        named = "no variant" if variant is None else f"the '{variant}' variant"
        raise NotFoundError(f"stored audio for turn {turn_index} with {named} of run", run_id)

    try:
        payload = engine.artefact_store.read(record.reference)
    except CallerError as exc:
        # The run recorded an artefact the store cannot produce: the file was
        # removed, or the configured root moved. 404 rather than 500 - the
        # server is fine, the recording is not there.
        raise NotFoundError(f"a readable recording for turn {turn_index} of run", run_id) from exc

    return _audio_response(payload, record.content_type, range_header)


@router.delete(
    "/{run_id}",
    summary="Delete a finished run, its evidence and its audio (admin or owner)",
    description=(
        "Removes the run, its conversation, turns, evaluations and reviewed references, "
        "then every stored audio file of the conversation, the full recording included. "
        "The suite and scenario are untouched. 409 for a run still in flight (close it "
        "with `bhashabench runs recover-stale`) and for the protected historical runs. "
        "Not reversible. Files that could not be removed are listed, never hidden."
    ),
    responses={
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    dependencies=[RunAccess.DELETE],
)
def delete_run(run_id: uuid.UUID, session: DbSession, engine: ReadingEngineDep) -> dict[str, Any]:
    # The engine's own store: the one the run's audio was written through. A
    # second store built from settings could point elsewhere and report
    # "0 files deleted" while the recordings stayed on disk.
    return retention_service.delete_run(session, engine.artefact_store, run_id).as_dict()


class AudioLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_index: int | None = Field(
        default=None, ge=0, description="The turn whose audio to open; omit for the recording."
    )
    variant: Literal["original", "degraded"] | None = None
    ttl_seconds: int = Field(default=300, ge=1, le=900)


@router.post(
    "/{run_id}/audio-links",
    summary="Mint a signed, expiring link to one stored recording",
    description=(
        "Returns a URL that opens exactly one audio file - one turn's (and variant's) or "
        "the full recording - without a session, for at most 15 minutes. The link names "
        "its minter, whose access is checked again on every use, so removing them from "
        "the workspace revokes it; rotating SECRET_KEY revokes every link. 404 when the "
        "run has no such audio."
    ),
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse}},
    dependencies=[RunAccess.VIEW],
)
def mint_audio_link(
    run_id: uuid.UUID,
    body: AudioLinkRequest,
    principal: CurrentPrincipal,
    session: DbSession,
    engine: ReadingEngineDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    prefix = f"{settings.api_v1_prefix}/test-runs/{run_id}"
    if body.turn_index is None:
        if _recording_of(session, run_id).get("status") != "stored":
            raise NotFoundError("a stored recording for run", run_id)
        path, variant = f"{prefix}/recording/audio", None
    else:
        report = engine.report(run_id)
        if not any(
            a.turn_index == body.turn_index and a.variant == body.variant for a in report.artefacts
        ):
            raise NotFoundError(f"stored audio for turn {body.turn_index} of run", run_id)
        path, variant = f"{prefix}/artifacts/{body.turn_index}/audio", body.variant
    query, expires_at = signing.mint(
        settings.secret_key,
        path=path,
        variant=variant,
        user_id=principal.user_id,
        now=utc_now(),
        ttl=timedelta(seconds=body.ttl_seconds),
    )
    return {"url": f"{path}?{query}", "expires_at": expires_at.isoformat()}


@router.get(
    "/{run_id}/recording",
    summary="The full-conversation recording's manifest",
    description=(
        "Whether a recording was stored and, if so, its duration and the segment map: "
        "each span's turn, speaker, variant and the per-turn artefact it came from. "
        "`status` is `stored`, `failed` (with a reason), or `not_applicable` (no audio "
        "was exchanged). A run that has not finished has no recording yet (404). "
        "**Assembled after the run, not captured live:** turns are concatenated in "
        "order with no silence inserted, so inter-turn timing is not represented. A "
        "turn that could not be decoded is listed in `excluded`, never filled in."
    ),
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse}},
    dependencies=[RunAccess.VIEW],
)
def read_recording(run_id: uuid.UUID, session: DbSession) -> dict[str, Any]:
    return _recording_of(session, run_id)


def _recording_of(session: Session, run_id: uuid.UUID) -> dict[str, Any]:
    run = pipeline_repo.get_run(session, run_id)
    if run is None:
        raise NotFoundError("TestRun", run_id)
    recording = pipeline_repo.pipeline_metadata_of(run).get("recording")
    if recording is None:
        raise NotFoundError("a recording (the run has not finished) for run", run_id)
    return dict(recording)


@router.get(
    "/{run_id}/recording/audio",
    summary="Stream the full-conversation recording",
    description=(
        "16-bit mono WAV. Same access and environment rules as per-turn artefact audio; "
        "supports a single `Range` header."
    ),
    response_class=Response,
    responses={
        200: {"content": {"audio/wav": {}}},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    dependencies=[RunAudioAccess],
)
def read_recording_audio(
    run_id: uuid.UUID,
    session: DbSession,
    engine: ReadingEngineDep,
    settings: SettingsDep,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> Response:
    recording = _recording_of(session, run_id)
    if recording.get("status") != "stored":
        raise NotFoundError("a stored recording for run", run_id)
    try:
        payload = engine.artefact_store.read(str(recording["reference"]))
    except CallerError as exc:
        raise NotFoundError("a readable recording for run", run_id) from exc
    return _audio_response(payload, "audio/wav", range_header)


@router.get(
    "/{run_id}/report",
    response_model=RunReportResponse,
    summary="Read a run's full evidence",
    description=(
        "State, artefacts, caller state transitions and every stage that ran, "
        "with its measured duration.\n\n"
        "**Measurements, not judgements.** There is no accuracy score, no word "
        "error rate and no semantic verdict here. Those are in the run's "
        "evaluations (`/evaluations`), where WER and CER need a reviewed "
        "reference transcript per bot turn."
    ),
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such run."}},
    dependencies=[RunAccess.VIEW],
)
def read_report(run_id: uuid.UUID, engine: ReadingEngineDep) -> RunReportResponse:
    """The run's complete evidence."""
    report = engine.report(run_id)
    return RunReportResponse(
        run=_run(report),
        state_transitions=[dict(transition) for transition in report.state_transitions],
        artefacts=[_artefact(record) for record in report.artefacts],
        events=[
            StageEventResponse(
                turn_index=event.turn_index,
                stage=event.stage,
                status=event.status,
                duration_ms=event.duration_ms,
                detail=event.detail,
                evidence=event.evidence,
            )
            for event in report.events
        ],
    )


@router.get(
    "/bot-adapters/available",
    response_model=BotAdapterListResponse,
    summary="List the bot adapters",
    description=(
        "Every registered adapter with its capabilities and whether this "
        "deployment has configured it. Only `http` has "
        "`contacts_external_system: true`; it exchanges text, never audio, and "
        "is never the default, so the default configuration contacts nothing."
    ),
    dependencies=[Authenticated],
)
def list_adapters(settings: SettingsDep) -> BotAdapterListResponse:
    """What bot adapters exist, and which modes a run may use."""
    selected = settings.pipeline_bot_adapter
    return BotAdapterListResponse(
        selected=selected,
        adapters=[
            BotAdapterResponse(
                name=capabilities.name,
                display_name=capabilities.display_name,
                selected=capabilities.name == selected,
                contacts_external_system=capabilities.contacts_external_system,
                supports_sessions=capabilities.supports_sessions,
                supports_caller_barge_in=capabilities.supports_caller_barge_in,
                requires_credentials=capabilities.requires_credentials,
                accepts_containers=sorted(capabilities.accepts_containers),
                notes=list(capabilities.notes),
                available=adapter_unavailable_reason(capabilities.name, settings) is None,
                unavailable_reason=adapter_unavailable_reason(capabilities.name, settings),
            )
            for capabilities in describe_adapters()
        ],
        execution_modes=sorted(mode.value for mode in IMPLEMENTED_MODES),
    )


__all__ = ["get_engine", "get_engine_factory", "get_reading_engine", "router"]
