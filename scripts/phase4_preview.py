"""Local-only positions and general desk with synthetic option books."""
import sys

import uvicorn
from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from option_desk.config import Settings
from option_desk.positions.evaluate import PositionInput, RuleSettings, evaluate_positions
from option_desk.positions.group_quotes import evaluate_groups
from option_desk.positions.groups import Group
from option_desk.positions.market import is_us_equity_rth
from option_desk.positions.replay import position_replays
from option_desk.replay import iter_replay, list_scenarios, scenario_ids
from option_desk.web.app import EvaluateBody, _evaluation_payload
from scripts.phase3_preview import create_preview, offline
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, RECEIVED_AT


def register(app):
    @app.get("/api/positions/replays")
    def replay_positions():
        return {"scenarios": position_replays()}

    def language(request):
        return "en" if request.headers.get("X-Option-Desk-Lang") == "en" else "zh"

    @app.get("/api/demos")
    def demos(request: Request):
        return {"scenarios": list_scenarios(language(request))}

    @app.post("/api/demos/{scenario}")
    def demo(scenario: str, request: Request):
        if scenario not in scenario_ids():
            raise HTTPException(404)
        events = iter_replay(scenario, language(request))
        return StreamingResponse((event.to_sse() for event in events), media_type="text/event-stream")

    @app.post("/api/positions/evaluate")
    def pricing(body: EvaluateBody):
        if len({p.id for p in body.positions}) != len(body.positions):
            raise HTTPException(422, "Duplicate position ID")
        settings = Settings(_env_file=None)
        rules = RuleSettings(**body.settings.model_dump())
        groups, wheel = [], []
        for p in body.positions:
            if isinstance(p, Group):
                groups.append(p)
            else:
                wheel.append(PositionInput(**p.model_dump(exclude={"legs"})))

        def book(ticker, expiry, spot, day, settings):
            dte = (expiry - day).days
            return synthetic_chain(ticker=ticker, as_of=day, dtes=(dte,))[expiry] if 0 < dte <= 1100 else []

        def single(ticker, expiry, spot, day, settings, right):
            return [q for q in book(ticker, expiry, spot, day, settings) if q.right == right]

        kwargs = dict(rules=rules, now=RECEIVED_AT, settings=settings, spot_lookup=lambda _: 100)
        data = evaluate_groups(groups, book_lookup=book, **kwargs)
        data.extend(_evaluation_payload(v) for v in evaluate_positions(wheel, as_of=AS_OF, quote_lookup=single, **kwargs))
        by_id = {item["positionId"]: item for item in data}
        return dict(evaluations=[by_id[p.id] for p in body.positions], fetchedAt=RECEIVED_AT.isoformat(),
                    marketOpen=is_us_equity_rth(RECEIVED_AT))

    @app.post("/api/positions/roll-candidates")
    def no_real_rolls():
        return dict(candidates=[], current=None, fetchedAt=RECEIVED_AT.isoformat(), marketOpen=False)

    return ("positions", "replay", "replay/positions", "privacy", "about", *(f"replay/{s}" for s in scenario_ids()))


if __name__ == "__main__":
    sys.addaudithook(offline)
    uvicorn.run(create_preview(phase=4, register=register), host="127.0.0.1", port=5175,
                proxy_headers=False, access_log=False)
