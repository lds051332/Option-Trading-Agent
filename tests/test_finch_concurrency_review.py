"""Reproduce Finch races with temporary SQLite, signed requests and a controlled clock."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from tests.test_finch_app import make_desk
from tests.test_finch_general_tasks import invoke


@pytest.mark.parametrize("operation", ["answer", "cancel"])
def test_failed_receipt_write_rolls_back_task(make_desk, monkeypatch, operation):
    desk = make_desk(web_general=True, finch_general=True)
    task = invoke(desk)
    desk.runner.process(task)
    before = desk.store.get_task(task)
    submitted = []
    monkeypatch.setattr(desk.runner, "submit", submitted.append)

    def request():
        return desk.answer(task, "现金5万", key="same") if operation == "answer" else desk.cancel(task)

    def unavailable(*_):
        raise OSError("simulated storage failure")

    with monkeypatch.context() as m:
        m.setattr(desk.store, "put_reply", unavailable)
        assert request().status_code == 500
    assert desk.store.get_task(task) == before
    assert not submitted
    assert request().status_code == (202 if operation == "answer" else 200)
    assert submitted == ([task] if operation == "answer" else [])


def test_concurrent_same_key_receipt_and_conflict(make_desk, monkeypatch):
    desk = make_desk(web_general=True, finch_general=True)
    task = invoke(desk)
    desk.runner.process(task)
    before = desk.store.get_task(task)
    submitted = []
    monkeypatch.setattr(desk.runner, "submit", submitted.append)
    start = Barrier(8)

    def answer(amount):
        start.wait(timeout=10)
        return desk.answer(task, amount, key="same")

    with ThreadPoolExecutor(max_workers=8) as workers:
        responses = list(workers.map(answer, ["现金5万", "现金6万"] * 4))
    for group in (responses[::2], responses[1::2]):
        assert len({(r.status_code, r.content) for r in group}) == 1
    assert sorted({r.status_code for r in responses}) == [202, 409]
    assert all(r.json()["code"] == "idempotency_conflict" for r in responses if r.status_code == 409)
    assert desk.store.get_task(task).sequence == before.sequence + 1
    assert submitted == [task]


def test_deadline_rechecked_after_waiting_for_database(make_desk, monkeypatch):
    from contextlib import contextmanager
    from option_desk.finch.general_worker import GeneralJob

    desk = make_desk(web_general=True, finch_general=True)
    key = invoke(desk)
    row = desk.store.transition(key, {"queued"}, status="working")
    now = row.deadline_at - 1
    desk.runner._clock = lambda: now
    job = GeneralJob(desk.runner, row)
    transaction = desk.store.transaction

    @contextmanager
    def delayed_write():
        nonlocal now
        with transaction():
            now = row.deadline_at
            yield

    monkeypatch.setattr(desk.store, "transaction", delayed_write)
    assert not job.update(status="completed", message="late result", progress_percent=100)
    saved = desk.store.get_task(key)
    assert saved.status == "expired" and not saved.message and not saved.params and not saved.texts


def test_poll_at_exact_deadline(make_desk):
    import time
    from datetime import datetime, timezone

    now = int(time.time())
    desk = make_desk(web_general=True, finch_general=True, clock=lambda: now)
    key = invoke(desk, deadline=datetime.fromtimestamp(now + 1, timezone.utc))
    now += 1
    assert desk.poll(key).json()["status"] == "expired"


def test_recover_analyze_does_not_rewind_or_allow_stale_writes(make_desk, monkeypatch):
    from option_desk.finch.general_worker import GeneralJob
    from option_desk.finch.runner import Runner
    from option_desk.stream import stream_event

    desk = make_desk(web_general=True, finch_general=True)
    task = invoke(desk, "看涨 NVDA 现金5万 预算2000")
    monkeypatch.setattr(desk.runner, "_analyze_general", lambda *args: None)
    desk.runner.process(task)
    interrupted = desk.store.transition(task, {"working"}, progress_percent=80, progress_stage="desk")
    assert interrupted.params["phase"] == "analyze"
    old_job = GeneralJob(desk.runner, interrupted)
    observed = []

    def replay(*args, **kwargs):
        for event in ("regime_started", "screen_started", "scout_search_started", "desk_started"):
            row = desk.store.get_task(task)
            assert not old_job.update(status="completed", message="wrong round")
            observed.append((row.progress_percent, row.progress_stage))
            yield stream_event(event)
        yield stream_event("run_error")

    runner = Runner(desk.store, desk.runner._config, pipeline=replay)
    runner.recover()
    runner.process(task)
    assert observed == [(80, "desk")] * 4
    assert desk.store.get_task(task).status == "failed"
