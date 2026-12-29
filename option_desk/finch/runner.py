from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime, timezone

from option_desk.config import apply_run_overrides, get_settings
from option_desk.finch.config import FinchConfig
from option_desk.finch.general_worker import GeneralJob
from option_desk.finch.general_render import render_general_run
from option_desk.finch.job import OwnedJob
from option_desk.finch.parse import MAX_CASH, DeskRequest
from option_desk.finch.render import render_run
from option_desk.finch.store import COMPLETED, QUEUED, WORKING, Store
from option_desk.finch.text import ft
from option_desk.pipeline import iter_desk
from option_desk.schemas import DeskRun
from option_desk.stream import StreamEvent

log = logging.getLogger(__name__)

Pipeline = Callable[..., Iterator[StreamEvent]]

RATE_LIMIT_MARKERS = ("rate limit", "too many requests")


def utc_stamp(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Progress:
    """Map iter_desk events onto a monotonic percent + localized stage."""

    def __init__(self, language: str, tickers: list[str]) -> None:
        self._lang = language
        self._tickers = tickers or [""]
        self._last: tuple[int, str] | None = None

    def _ticker_band(self, ticker: str | None, offset: float) -> int:
        index = self._tickers.index(ticker) if ticker in self._tickers else 0
        return 15 + int(35 * (index + offset) / len(self._tickers))

    def _map(self, event: StreamEvent) -> tuple[int, str] | None:
        lang = self._lang
        if event.type == "regime_started":
            return 8, ft(lang, "stage_regime")
        if event.type == "screen_started":
            return self._ticker_band(event.ticker, 0), ft(lang, "stage_screen", ticker=event.ticker)
        if event.type == "calendar_started":
            return self._ticker_band(event.ticker, 0.5), ft(lang, "stage_calendar", ticker=event.ticker)
        if event.type == "scout_search_started":
            return 55, ft(lang, "stage_scout")
        if event.type == "scout_llm_started":
            return 68, ft(lang, "stage_classify")
        if event.type == "desk_started":
            return 80, ft(lang, "stage_desk")
        return None

    def step(self, event: StreamEvent) -> tuple[int, str] | None:
        value = self._map(event)
        if value is None or value == self._last:
            return None
        if self._last is not None and value[0] < self._last[0]:
            return None
        self._last = value
        return value


class Runner:
    """Runs admitted tasks on a small thread pool so the web desk process is never involved."""

    def __init__(
        self,
        store: Store,
        config: FinchConfig,
        *,
        pipeline: Pipeline | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._config = config
        self._pipeline = pipeline or iter_desk
        self._clock = clock
        self._queue: queue.Queue[str] = queue.Queue()

    def recover(self) -> None:
        """Single-process startup only, before creating any workers."""
        for merchant_task_id in self._store.resumable_ids():
            task = self._store.get_task(merchant_task_id)
            if task and task.status == WORKING:
                self._store.transition(merchant_task_id, {WORKING}, expected_sequence=task.sequence,
                                       status=QUEUED, now=self._clock())
            self._queue.put(merchant_task_id)

    def start(self) -> None:
        self.recover()
        for index in range(self._config.max_concurrency):
            threading.Thread(target=self._work, name=f"finch-desk-{index}", daemon=True).start()

    def submit(self, merchant_task_id: str) -> None:
        self._queue.put(merchant_task_id)

    def _work(self) -> None:
        while True:
            merchant_task_id = self._queue.get()
            try:
                self.process(merchant_task_id)
            except Exception:
                # OwnedJob handles analysis failures using its own sequence. A store
                # failure here gives us no authority over a possibly reclaimed task.
                log.error("finch worker could not process task %s", merchant_task_id)
            finally:
                self._queue.task_done()

    def _analyze_general(self, job: GeneralJob, names, view):
        settings = apply_run_overrides(get_settings(), tickers=names, cash=view.cash, language=job.lang,
                                       desk_mode="general", trade_view=view)
        progress = _Progress(job.lang, names)
        events = self._pipeline(names, as_of=None, settings=settings)
        run = None
        try:
            while job.current():
                event = next(events, None)
                if event is None or not job.current():
                    break
                if event.type == "run_error":
                    job.fail()
                    return
                if event.type == "run_finished":
                    if event.data.get("failure_code") == "market_data_unavailable":
                        job.fail("market_data_unavailable", "行情服务暂不可用。" if job.lang == "zh" else
                                 "Market data is temporarily unavailable.")
                        return
                    run = DeskRun.model_validate(event.data["run"])
                    break
                if step := progress.step(event):
                    if step[0] < (job.task.progress_percent or 0):
                        continue
                    if not job.update(progress_percent=step[0], progress_stage=step[1]):
                        return
        finally:
            if close := getattr(events, "close", None):
                close()
        if not job.current():
            return
        if (not run or run.view != view or run.language != job.lang
                or [d.ticker for d in run.desk.decisions] != names):
            job.fail()
            return
        message = render_general_run(run)
        job.update(status=COMPLETED, texts=[], params=None, message=message, progress_percent=100,
                   progress_stage=ft(job.lang, "stage_done"), completed_at=utc_stamp(self._clock()))

    def process(self, merchant_task_id: str) -> None:
        task = self._store.get_task(merchant_task_id)
        if task is None or task.status != QUEUED:
            return
        data = task.params
        if not isinstance(data, dict) or "version" in data or data.get("mode") not in ("put", "call"):
            GeneralJob(self, task).process()
            return
        WheelJob(self, task).process()


class WheelJob(OwnedJob):
    def _resume(self):
        request = DeskRequest.from_dict(self.task.params or {})
        lang = request.language
        call = request.mode == "call"
        unsized = not call and request.cash is None
        settings = apply_run_overrides(
            get_settings(),
            tickers=request.tickers,
            delta=request.delta,
            cash=None if call else (MAX_CASH if unsized else request.cash),
            language=lang,
            desk_mode=request.mode,
            shares=request.shares if call else None,
            cost_basis=(request.cost_basis or 0.0) if call else None,
            csp_one_contract=unsized,
        )
        progress = _Progress(lang, request.tickers)
        run: DeskRun | None = None
        events = self.runner._pipeline(request.tickers, as_of=date.today(), settings=settings)
        try:
            while self.current():
                event = next(events, None)
                if event is None or not self.current():
                    break
                if event.type == "run_finished":
                    run = DeskRun.model_validate(event.data["run"])
                elif event.type == "run_error":
                    self.fail()
                    return
                elif step := progress.step(event):
                    if step[0] < (self.task.progress_percent or 0):
                        continue
                    if not self.update(progress_percent=step[0], progress_stage=step[1]):
                        return
        finally:
            close = getattr(events, "close", None)
            if callable(close):
                close()
        if not self.current():
            return
        if run is None:
            self.fail()
            return
        rate_limited = any(marker in warning.lower() for warning in run.warnings for marker in RATE_LIMIT_MARKERS)
        if not run.snapshots and rate_limited:
            self.fail("market_data_unavailable", ft(lang, "err_data"))
            return
        self.update(status=COMPLETED, message=render_run(run, request), progress_percent=100,
                    progress_stage=ft(lang, "stage_done"), completed_at=utc_stamp(self.clock()))
