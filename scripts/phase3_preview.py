"""Run with python -m scripts.phase3_preview. Local synthetic General Desk only."""
import re
import sys
from datetime import timedelta
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from option_desk.config import Settings
from option_desk.general.desk import trace_general_desk
from option_desk.general.earnings import calendar_evidence
from option_desk.general.screen import assemble_general_snapshot
from option_desk.general.validation import GeneralInputError, validate_general_request
from option_desk.schemas import DeskRun
from option_desk.stream import stream_event
from tests.general_fixtures import synthetic_chain
from tests.phase2_general_vectors import AS_OF, CLOSES, RECEIVED_AT


def events(tickers, view, lang):
    settings = Settings(_env_file=None, output_language=lang)
    snaps = []
    for ticker in tickers:
        yield stream_event("screen_started", ticker=ticker).to_sse()
        gate = calendar_evidence(ticker, AS_OF, [AS_OF + timedelta(days=12)] if view.require_earnings else [], [], {})
        # Select a fixed history for demos that require a particular IV regime.
        # Eligibility, fills, reserves and the risk gates still run in the real screener.
        regime = "normal"
        if view.require_earnings or view.requested_kind in {
            "LONG_CALL", "LONG_PUT", "LEAPS_CALL", "LONG_STRADDLE", "PROTECTIVE_PUT",
        }:
            regime = "low"
        elif view.requested_kind == "IRON_BUTTERFLY":
            regime = "high"
        snap = assemble_general_snapshot(
            ticker=ticker, spot=100, as_of=AS_OF, view=view,
            quotes_by_expiry=synthetic_chain(ticker=ticker, dtes=(35, 90, 400)),
            closes=CLOSES[regime], calendar=gate, settings=settings, n_tickers=len(tickers),
        )
        snaps.append(snap)
        yield stream_event("screen_done", ticker=ticker, snapshot=snap.model_dump(mode="json")).to_sse()
        yield stream_event("calendar_started", ticker=ticker).to_sse()
        yield stream_event("calendar_done", ticker=ticker, calendar=gate.model_dump(mode="json")).to_sse()
    traced = trace_general_desk(snaps, [], view, settings, None, n_tickers=len(tickers))
    yield stream_event("desk_done", desk=traced.output.model_dump(mode="json"), changes=[]).to_sse()
    run = DeskRun(as_of=AS_OF, fetched_at=RECEIVED_AT, cash=view.cash, snapshots=snaps, events=[],
                  desk=traced.output, language=lang, mode="general", view=view, llm_label="offline")
    yield stream_event("run_finished", run=run.model_dump(mode="json")).to_sse()


def create_preview(*, phase=3, register=None, wheel=None):
    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/assets", StaticFiles(directory=dist / "assets"))
    notice = f"Phase {phase} · 本地模拟数据 · Offline preview · Spot $100"
    if phase == 4:
        notice = "Phase 4 · 本地模拟数据 · Offline preview · 2026-12-01 · Spot $100"
    @app.get("/api/me")
    def me():
        return dict(ok=True, tickers=["NVDA"], cash=50000, delta=.15, shares=100, cost_basis=75,
                    language="zh", suggested_language="zh", ads=None, general=True, preview=f"phase{phase}-offline")

    @app.post("/api/runs")
    def run(body: dict):
        if wheel and body.get("mode") in ("call", "put"):
            return wheel(body)
        if body.get("mode") != "general":
            raise HTTPException(403, "General desk offline preview only.")
        keys = ("tickers", "cash", "risk_budget", "direction", "target_price",
                "require_earnings", "holdings", "requested_kind")
        try:
            tickers, view = validate_general_request(**{key: body[key] for key in keys if key in body})
        except GeneralInputError as exc:
            raise HTTPException(422, str(exc)) from None
        return StreamingResponse(events(tickers, view, "en" if body.get("language") == "en" else "zh"),
                                 media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    extra_paths = register(app) if register else ()

    @app.get("/{path:path}")
    def ui(path: str):
        if path in ("favicon.png", "apple-touch-icon.png"):
            return FileResponse(dist / path)
        if path not in ("", "general") and path not in extra_paths:
            raise HTTPException(404)
        html = re.sub(r'<link\b[^>]*https://fonts\.[^>]*>', '', (dist / "index.html").read_text(encoding="utf-8"))
        html = html.replace("<body>", '<body data-offline-preview data-sample-date="' + AS_OF.isoformat() + '"><aside style="background:#1b2b43;color:#d9b773;text-align:center;'
                            'padding:6px;font:13px/1.5 system-ui">' + notice + '</aside>')
        return HTMLResponse(html, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        })

    return app


def offline(event, args):
    if event == "socket.connect" and args[1][0] in ("127.0.0.1", "::1"):
        return
    if event == "socket.getaddrinfo" and args[0] in ("127.0.0.1", "::1"):
        return
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise PermissionError("Local preview only")


if __name__ == "__main__":
    sys.addaudithook(offline)
    uvicorn.run(create_preview(), host="127.0.0.1", port=5174, proxy_headers=False, access_log=False)
