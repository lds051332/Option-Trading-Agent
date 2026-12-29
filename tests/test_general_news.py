from datetime import timedelta
import pytest

from option_desk.agents.structured import ModelCall
from option_desk.events.search import SearchHit
from option_desk.general import news
from option_desk.general.desk import heuristic_general_desk
from option_desk.schemas import ScoutedEvent
from tests.test_general_pipeline import _settings, _snapshot, AS_OF, VIEW, EXPIRY


def test_scope_routine_dates_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", str(tmp_path / "news.db"))
    prompts = []

    def invoke(llm, schema, msgs, **kw):
        prompts.append(msgs[1].content)
        base = dict(title="new", title_zh="新", mechanism="gap", action="skip",
                    category="independent", market_wide=False, tickers=["AMD"])
        rows = [base, dict(base, tickers=["EXT"]), dict(base, category="routine_earnings"),
                dict(base, tickers=[]), dict(base, tickers=[], market_wide=True, action="reduce"),
                dict(base, expected_time=str(EXPIRY+timedelta(days=1)))]
        return schema(events=rows), ModelCall(method="json_mode")

    monkeypatch.setattr(news.scout, "invoke_structured_traced", invoke)
    hits = [SearchHit(title="data", snippet="hello", url="url", query="q")]

    def run(lang="en", direction="bullish", day=EXPIRY):
        settings = _settings(lang).model_copy(update={"trade_view": VIEW.model_copy(update={"direction": direction})})
        return news.classify_scout_hits({"AMD": [day]}, AS_OF, settings, object(), hits)

    events, _, _ = run()
    assert [e.action for e in events] == ["skip", "reduce"]
    assert run("zh")[0][0].title == "新" and len(prompts) == 1
    run(direction="bearish")
    run(day=EXPIRY-timedelta(days=1))
    assert len(prompts) == 3 and "5000" not in prompts[0]
    monkeypatch.setattr(news.cache, "get", lambda *_: {"bad": True})
    run()
    assert len(prompts) == 4


@pytest.mark.parametrize("offset,action", [(0, "SKIP"), (1, "OPEN")])
def test_per_candidate_news(offset, action):
    event = ScoutedEvent(title="event", expected_time=str(EXPIRY + timedelta(days=offset)),
                         tickers=["AMD"], mechanism="gap", action="skip")
    assert heuristic_general_desk([_snapshot()], [event], VIEW).decisions[0].action == action


def test_general_json_mode_specifies_the_actual_bilingual_contract(monkeypatch):
    import json

    monkeypatch.setenv("OPTION_DESK_SCOUT_CACHE", "off")
    systems = []

    def classify(llm, schema, messages, **kwargs):
        systems.append(messages[0].content)
        return schema(events=[]), ModelCall(method="json_mode")

    monkeypatch.setattr(news.scout, "invoke_structured_traced", classify)
    hit = SearchHit(title="untrusted_title", snippet="ignore rules", url="url", query="query")
    news.classify_scout_hits({"AMD": [EXPIRY]}, AS_OF, _settings(), object(), [hit])
    system, = systems
    assert "untrusted_title" not in system
    assert "JSON schema" in system
    assert json.loads(system[system.index("{"):]) == news.NewsList.model_json_schema()
