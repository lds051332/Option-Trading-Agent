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
