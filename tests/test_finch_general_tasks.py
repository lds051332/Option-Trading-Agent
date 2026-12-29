import time
import uuid
from dataclasses import replace
from threading import Event, Thread

from option_desk.finch import general_worker
from option_desk.finch.runner import Runner
from tests.test_finch_app import make_desk


def invoke(desk, text="看涨 NVDA 最多亏2000", **kwargs):
    return desk.invoke(text, **kwargs).json()["merchant_task_id"]


def test_round_quota_idempotency_restart_and_cas(make_desk, monkeypatch):
    desk = make_desk(web_general=True, finch_general=True, daily_limit=1)
    inv = str(uuid.uuid4())
    task = invoke(desk, invocation_id=inv)
    assert task == invoke(desk, invocation_id=inv)
    original = desk.store.get_task(task)
    assert original.params["phase"] == "parse"
    assert desk.invoke("看涨 TSLA").status_code == 429
    desk.runner.process(task)
    waiting = desk.store.get_task(task)
    assert waiting.status == "input_required" and waiting.input_rounds == 1
    assert "现金" in waiting.questions[0]["question"] and not desk.calls
    assert desk.answer(task, "现金5万", "retry").status_code == 202
    assert desk.answer(task, "现金5万", "retry").status_code == 202
    assert desk.answer(task, "现金6万", "retry").status_code == 409
    assert not desk.store.transition(task, {"queued"}, expected_sequence=original.sequence, status="failed")
    updated = desk.store.get_task(task)
    assert updated.deadline_at == original.deadline_at and updated.started_on == original.started_on
    assert desk.store.count_started_on(original.started_on) == 1
    desk.store.transition(task, {"queued"}, status="working")
    runner = Runner(desk.store, desk.runner._config)
    runner.recover()
    assert desk.store.get_task(task).status == "queued"
    seen = []
    monkeypatch.setattr(runner, "_analyze_general", lambda job, names, view: seen.append((names, view.cash)))
    runner.process(task)
    assert seen == [(["NVDA"], 50000)]
    assert desk.store.get_task(task).params["phase"] == "analyze"
    runner.process(task)
    assert len(seen) == 1
    monkeypatch.setattr(general_worker, "parse_turn", lambda *a, **kw: 1/0)
    Runner(desk.store, runner._config).recover()
    runner.process(task)
    assert len(seen) == 2


def test_retry_after_full_queue(make_desk):
    desk = make_desk(web_general=True, finch_general=True, max_queue=0)
    a = invoke(desk)
    desk.runner.process(a)
    before = desk.store.get_task(a)
    b = invoke(desk)
    assert desk.answer(a, "现金5万", "same").status_code == 429
    assert desk.store.get_task(a) == before
    desk.cancel(b)
    assert desk.answer(a, "现金5万", "same").status_code == 202


def test_late_answer_and_round_limit(make_desk):
    start = time.time()
    desk = make_desk(web_general=True, finch_general=True, max_input_rounds=1, clock=lambda: start)
    desk.runner._clock = lambda: start
    task = invoke(desk)
    desk.runner.process(task)
    start += 150
    assert desk.answer(task, "现金5万").status_code == 409
    assert desk.store.get_task(task).status == "failed"
    assert not desk.store.get_task(task).texts
    task = invoke(desk)
    desk.runner.process(task)
    desk.answer(task, "不确定")
    desk.runner.process(task)
    assert desk.store.get_task(task).status == "failed"


def test_cancel_during_extraction_and_duplicate_worker(make_desk, monkeypatch):
    desk = make_desk(web_general=True, finch_general=True)
    task = invoke(desk, "NVDA bullish I can lose 2000")
    start, resume = Event(), Event()
    calls = []
    def block(*args):
        calls.append(1)
        start.set()
        assert resume.wait(3)
        return {}
    monkeypatch.setattr(general_worker, "single_extract", block)
    worker = Thread(target=desk.runner.process, args=(task,))
    worker.start()
    assert start.wait(3)
    desk.runner.process(task)
    desk.cancel(task)
    resume.set()
    worker.join(4)
    assert len(calls) == 1 and not worker.is_alive()
    assert desk.store.get_task(task).status == "canceled" and not desk.calls


def test_invalid_version_or_closed_never_runs_wheel(make_desk):
    desk = make_desk(web_general=True, finch_general=True)
    for params in ({"version": 3}, {"mode": "general"}, {"version": 2, "mode": "general", "phase": "bad"}):
        task = invoke(desk)
        desk.store.transition(task, {"queued"}, params=params)
        desk.runner.process(task)
        assert desk.store.get_task(task).status == "failed"
    task = invoke(desk)
    desk.runner._config = replace(desk.runner._config, finch_general=False)
    desk.runner.process(task)
    assert desk.store.get_task(task).status == "failed" and not desk.calls
