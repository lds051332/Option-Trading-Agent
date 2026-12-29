"""Emit synthetic two-sided SSE from fixed quotes for the offline Chrome test."""
import json
import sys
from datetime import timedelta

from option_desk.config import Settings
from option_desk.general.desk import trace_general_desk
from option_desk.general.earnings import calendar_evidence
from option_desk.general.screen import assemble_general_snapshot
from option_desk.schemas import DeskRun, TradeView
from option_desk.stream import stream_event
from tests.phase2_general_vectors import AS_OF, EXPIRY, ROWS, CLOSES, RECEIVED_AT, fixed_quote


def emit(body):
    ticker, = body["tickers"]
    settings = Settings(_env_file=None, output_language=body["language"])
    view = TradeView.model_validate(body)
    event = view.require_earnings
    gate = calendar_evidence(ticker, AS_OF, [AS_OF+timedelta(days=12)] if event else [], [], {})
    quotes = [fixed_quote(r, ticker=ticker, contract_id=f"{ticker}-{r.right}-{r.strike}") for r in ROWS[:9]]
    if view.direction == "neutral":
        # Half-cent wing midpoint gives a $360.50 unit loss and fractional breakevens.
        quotes[0] = fixed_quote(ROWS[0], ticker=ticker, contract_id=f"{ticker}-P-85",
                                bid=.46, ask=.55, mid=.505, spread_pct=.1782)
    snap = assemble_general_snapshot(ticker=ticker, spot=100, as_of=AS_OF, view=view,
                                     quotes_by_expiry={EXPIRY: quotes}, closes=CLOSES["low" if event else "normal"],
                                     calendar=gate, settings=settings, n_tickers=1)
    output = trace_general_desk([snap], [], view, settings, None).output
    run = DeskRun(as_of=AS_OF, fetched_at=RECEIVED_AT, cash=view.cash, snapshots=[snap], events=[], desk=output,
                  language=body["language"], mode="general", view=view)
    for e in (stream_event("screen_started", ticker=ticker),
              stream_event("screen_done", ticker=ticker, snapshot=snap.model_dump(mode="json")),
              stream_event("desk_done", desk=output.model_dump(mode="json")),
              stream_event("run_finished", run=run.model_dump(mode="json"))):
        sys.stdout.write(e.to_sse())


if __name__ == "__main__":
    emit(json.load(sys.stdin))
