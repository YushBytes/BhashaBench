"""Runs an automatic bot test to its end: one conversation after another.

`BotTestRunner` drives each unfinished test on the server's event loop. A test
is claimed with a PostgreSQL lock, so with several workers exactly one runs it,
and a test whose worker died is picked up again by the next sweep. A
conversation that was interrupted half way cannot be resumed honestly - the
bot's session is gone - so it is closed as abandoned ("could not be judged")
and the test goes on to the next one.

A test waits for a run slot instead of failing: the 503 a person gets when
every slot is taken is the wrong answer for a queue.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings
from app.models.bot_test import BotTestStatus
from app.models.test_run import RunStatus, TestRun
from app.pipeline.errors import RunCapacityExhaustedError
from app.pipeline.worker import SessionFactory, finish_crashed
from app.repositories import bot_tests as repo
from app.repositories import evaluations as evaluation_repo
from app.services import booking_check, check_service, evaluation_service
from app.utils.timing import utc_now

logger = logging.getLogger("bhashabench.pipeline.bot_test")

TERMINAL = (RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED)
SLOT_WAIT_SECONDS = 1.0
SWEEP_SECONDS = 10.0
MAX_TESTS = 2
"""Tests driven at once by one process. Each holds database connections, and
the run slots (two by default) are the real limit on work done."""


class Executor(Protocol):
    settings: Settings
    session_factory: SessionFactory

    async def execute(self, run_id: uuid.UUID) -> None: ...


class BotTestRunner:
    def __init__(self) -> None:
        self._tasks: dict[uuid.UUID, asyncio.Task[None]] = {}
        self._loop: asyncio.Task[None] | None = None
        self._stopping = False
        self._watches: dict[uuid.UUID, booking_check.Watch | None] = {}

    def submit(self, test_id: uuid.UUID, executor: Executor) -> None:
        """Start a test here, unless it already runs here or this process is
        full - then a later sweep starts it."""
        if self._stopping or test_id in self._tasks or len(self._tasks) >= MAX_TESTS:
            return
        task = asyncio.get_running_loop().create_task(self._guarded(test_id, executor))
        self._tasks[test_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(test_id, None))

    async def _guarded(self, test_id: uuid.UUID, executor: Executor) -> None:
        try:
            await self._drive(test_id, executor)
        except Exception as exc:  # the next sweep retries it
            logger.warning(
                "pipeline.bot_test_interrupted",
                extra={"bot_test_id": str(test_id), "error": type(exc).__name__},
            )

    async def _drive(self, test_id: uuid.UUID, executor: Executor) -> None:
        guard = executor.session_factory()
        try:
            if not repo.try_lock(guard, test_id):
                return  # another worker has it
            while not self._stopping:
                run_id, interrupted = self._next(test_id, executor)
                if run_id is None:
                    return
                await self._converse(run_id, interrupted, executor)
        finally:
            guard.close()

    def _next(self, test_id: uuid.UUID, executor: Executor) -> tuple[uuid.UUID | None, bool]:
        """The next conversation, or `None` once the test is over."""
        session = executor.session_factory()
        try:
            test = repo.get(session, test_id)
            if test is None or test.status is not BotTestStatus.RUNNING:
                return None, False
            runs = repo.runs_of(session, [test_id])[test_id]
            scored = evaluation_repo.latest_evaluations(session, [r.id for r in runs])
            for run in runs:
                if run.status not in TERMINAL:
                    return run.id, run.status is RunStatus.RUNNING
                if run.id not in scored:
                    evaluation_service.evaluate(session, run.id)
            test.status = BotTestStatus.COMPLETED
            test.finished_at = utc_now()
            session.commit()
            return None, False
        finally:
            session.close()

    async def _converse(self, run_id: uuid.UUID, interrupted: bool, executor: Executor) -> None:
        error: Exception | None = (
            RuntimeError("the server stopped during this conversation") if interrupted else None
        )
        if error is None:
            try:
                session = executor.session_factory()
                try:
                    if run_id not in self._watches:  # kept while it waits for a slot
                        self._watches[run_id] = await booking_check.begin(
                            session, executor.settings, run_id
                        )
                finally:
                    session.close()
                await executor.execute(run_id)
            except RunCapacityExhaustedError:
                await asyncio.sleep(SLOT_WAIT_SECONDS)
                return  # untouched, so `_next` returns it again
            except Exception as exc:  # recorded on the run, never lost
                error = exc
        session = executor.session_factory()
        try:
            run = session.get(TestRun, run_id)
            if run is not None:
                session.refresh(run)
                if run.status not in TERMINAL:
                    # Whatever went wrong, the test must move on.
                    finish_crashed(
                        session, run_id, error or RuntimeError("the conversation did not finish")
                    )
                    session.commit()
            if (watch := self._watches.pop(run_id, None)) is not None and error is None:
                await booking_check.finish(session, watch)
            await check_service.judge(session, executor.settings, run_id)
        finally:
            session.close()

    # -- Lifecycle ----------------------------------------------------------

    def resume(self, executor: Executor) -> None:
        """Pick up every unfinished test nobody is running."""
        for test_id in self._unfinished(executor):
            self.submit(test_id, executor)

    @staticmethod
    def _unfinished(executor: Executor) -> list[uuid.UUID]:
        session = executor.session_factory()
        try:
            return repo.unfinished_ids(session)
        finally:
            session.close()

    def start(self, executor: Executor, *, sweep: bool) -> None:
        self._stopping = False
        if not sweep:
            return

        async def loop() -> None:
            while True:
                # First, not last: a server that cannot reach its database must
                # still start and stop at once.
                await asyncio.sleep(SWEEP_SECONDS)
                try:
                    for test_id in await asyncio.to_thread(self._unfinished, executor):
                        self.submit(test_id, executor)
                except Exception as exc:  # the loop outlives one bad sweep
                    logger.warning(
                        "pipeline.bot_test_sweep_failed", extra={"error": type(exc).__name__}
                    )

        self._loop = asyncio.get_running_loop().create_task(loop(), name="bot-tests")

    async def stop(self) -> None:
        """Finish the conversations in progress and leave the rest for later."""
        self._stopping = True
        if self._loop is not None:
            self._loop.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop
            self._loop = None
        await self.drain()

    async def drain(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)


@lru_cache(maxsize=1)
def bot_test_runner() -> BotTestRunner:
    """Process-wide, like the run worker."""
    return BotTestRunner()


__all__ = ["BotTestRunner", "bot_test_runner"]
