import pytest

from option_desk.finch.routing import route
from tests.test_finch_app import make_desk


@pytest.mark.parametrize("text,expected", [
    ("NVDA", "wheel"), ("NVDA CSP 100 shares", "wheel"), ("AAPL 套牢了", "wheel"),
    ("NVDA covered call", "wheel"), ("AAPL 卖 PUT", "wheel"),
    ("bull put spread on NVDA", "general"), ("buy put AAPL", "general"),
    ("TSLA 财报赌波动", "general"), ("AAPL 看涨", "general"),
    ("NVDA long strangle", "general"), ("只做铁蝶", "general"),
    ("不要买跨式", "clarify"), ("AAPL 看涨 NVDA 看跌", "clarify"),
    ("NVDA 买跨或者买宽跨", "clarify"), ("卖Put或买Call", "clarify"),
    ("NVDA 卖宽跨", "unsupported"), ("AAPL calendar spread", "general"), ("reverse calendar spread", "unsupported"),
    ("持股保护", "general"), ("NVDA short straddle", "unsupported"),
])
def test_routing(text, expected):
    assert route(text) == expected


@pytest.mark.parametrize("web,finch", [(False, False), (False, True), (True, False), (True, True)])
def test_flags(make_desk, web, finch):
    desk = make_desk(web_general=web, finch_general=finch)
    assert desk.runner._config.general_enabled == (web and finch)
    if not (web and finch):
        task_id = desk.invoke("NVDA 买 put").json()["merchant_task_id"]
        assert "未开放" in desk.poll(task_id).json()["message"]["content"][0]["text"]
        assert not desk.store.get_task(task_id).started_on and not desk.calls
    for text in ["NVDA 卖跨式", "NVDA 买跨或买宽跨"]:
        task = desk.store.get_task(desk.invoke(text).json()["merchant_task_id"])
        assert task.status == "completed" and not task.started_on
