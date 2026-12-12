"""Frozen outputs of the wheel desk (sell put / covered call).

The general-desk refactor must keep these byte-for-byte. Regenerate only when a
wheel behavior change is intended:

    .venv/Scripts/python -m tests.wheel_baseline --write
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from option_desk.agents.desk import enforce_desk_rules, snapshot_prompt, trace_desk
from option_desk.config import Settings
from option_desk.finch.parse import DeskRequest
from option_desk.finch.render import render_run
from option_desk.payoff import attach_payoffs
from option_desk.replay import iter_replay, scenario_ids
from option_desk.report import render_markdown
from option_desk.rewrite import decision_changes
from option_desk.schemas import (
    DeltaBucket,
    DeskAction,
    DeskMode,
    DeskOutput,
    DeskRun,
    Structure,
    TickerDecision,
    TickerSnapshot,
)
from tests.test_desk import _call_snap, _snap, _two_bucket_snap
from tests.test_payoff import _spread_snap

BASELINE = Path(__file__).parent / "golden" / "wheel_baseline.json"

# Keys the refactor may add on top of the frozen output. Everything else must match.
ALLOWED_NEW_KEYS = frozenset({
    "right", "provenance", "candidate_id", "candidates", "view", "kind", "breakevens",
    "max_profit_unbounded", "strategy_score", "blocked_reasons", "warnings", "daily_close_coverage",
})


def _dump(model) -> Any:
    return model.model_dump(mode="json")


def _open(ticker: str, structure: Structure, bucket: DeltaBucket, contract_id: str) -> TickerDecision:
    return TickerDecision(
        ticker=ticker,
        action=DeskAction.OPEN,
        structure=structure,
        delta_bucket=bucket,
        contract_id=contract_id,
        why="recorded proposal",
    )


def _traced(snaps: list[TickerSnapshot], cash: float, settings: Settings) -> dict[str, Any]:
    traced = trace_desk(snaps, [], cash, settings, None)
    return {
        "proposal": _dump(traced.proposal),
        "output": _dump(traced.output),
        "changes": decision_changes(traced.proposal, traced.output),
    }


def _stamped(
    decisions: list[TickerDecision],
    snaps: list[TickerSnapshot],
    cash: float,
    lang: str,
    mode: str = "put",
) -> dict[str, Any]:
    proposal = DeskOutput(decisions=decisions)
    out = attach_payoffs(enforce_desk_rules(proposal, snaps, cash, lang, mode=mode), snaps)
    return {"output": _dump(out), "changes": decision_changes(proposal, out)}


def _desk_cases() -> dict[str, Any]:
    put_en = Settings(tickers="NVDA", cash=55000, output_language="en")
    put_zh = Settings(tickers="NVDA", cash=55000, output_language="zh")
    call_zh = Settings(tickers="NVDA", desk_mode="call", shares=300, cost_basis=170, output_language="zh")
    call_en = Settings(tickers="NVDA", desk_mode="call", shares=300, cost_basis=200, output_language="en")
    spread = _spread_snap()
    no_shares = _call_snap()
    no_shares = no_shares.model_copy(
        update={
            "buckets": {
                DeltaBucket.STANDARD: no_shares.buckets[DeltaBucket.STANDARD].model_copy(
                    update={"csp_contracts": 0}
                )
            }
        }
    )
    std = DeltaBucket.STANDARD
    return {
        "put_csp_en": _traced([_snap("NVDA")], 55000, put_en),
        "put_csp_zh": _traced([_snap("NVDA")], 55000, put_zh),
        "put_two_bucket_zh": _traced([_two_bucket_snap()], 55000, put_zh),
        "put_low_cash_en": _traced([_snap("NVDA")], 10000, put_en),
        "put_two_tickers_cash_en": _traced([_snap("NVDA"), _snap("AMD")], 55000, put_en),
        "put_hard_skip_zh": _traced([_snap("NVDA", hard_skip=True)], 55000, put_zh),
        "put_spread_heuristic_en": _traced([spread], 55000, put_en),
        "put_spread_forced_en": _stamped(
            [_open("NVDA", Structure.BULL_PUT_SPREAD, std, "NVDA-2026-09-11-P-160")], [spread], 55000, "en"
        ),
        "put_spread_forced_zh": _stamped(
            [_open("NVDA", Structure.BULL_PUT_SPREAD, std, "NVDA-2026-09-11-P-160")], [spread], 55000, "zh"
        ),
        "put_spread_missing_en": _stamped(
            [_open("NVDA", Structure.BULL_PUT_SPREAD, std, "NVDA-2026-09-11-P-160")], [_snap("NVDA")], 55000, "en"
        ),
        "put_invented_zh": _stamped(
            [_open("NVDA", Structure.CSP, std, "NVDA-2026-09-11-P-999")], [_snap("NVDA")], 55000, "zh"
        ),
        "put_bucket_missing_en": _stamped(
            [_open("NVDA", Structure.CSP, DeltaBucket.CONSERVATIVE, "NVDA-2026-09-11-P-160")],
            [_snap("NVDA")],
            55000,
            "en",
        ),
        "put_structure_omitted_en": _stamped(
            [
                TickerDecision(
                    ticker="NVDA",
                    action=DeskAction.OPEN,
                    delta_bucket=std,
                    contract_id="NVDA-2026-09-11-P-160",
                    why="no structure given",
                )
            ],
            [_snap("NVDA")],
            55000,
            "en",
        ),
        "put_close_early_zh": _stamped(
            [TickerDecision(ticker="NVDA", action=DeskAction.CLOSE_EARLY, why="close it")],
            [_snap("NVDA")],
            55000,
            "zh",
        ),
        "put_model_omitted_en": _stamped([], [_snap("NVDA")], 55000, "en"),
        "put_cash_exhausted_en": _stamped(
            [
                _open("NVDA", Structure.CSP, std, "NVDA-2026-09-11-P-160"),
                _open("AMD", Structure.CSP, std, "AMD-2026-09-11-P-160"),
            ],
            [_snap("NVDA"), _snap("AMD")],
            55000,
            "en",
        ),
        "call_cc_zh": _traced([_call_snap()], 0, call_zh),
        "call_low_basis_en": _traced([_call_snap(cost_basis=200)], 0, call_en),
        "call_hard_skip_zh": _traced([_call_snap(hard_skip=True)], 0, call_zh),
        "call_bps_rejected_en": _stamped(
            [_open("NVDA", Structure.BULL_PUT_SPREAD, std, "NVDA-2026-09-11-C-180")],
            [_call_snap()],
            0,
            "en",
            mode="call",
        ),
        "call_csp_coerced_en": _stamped(
            [_open("NVDA", Structure.CSP, std, "NVDA-2026-09-11-C-180")], [_call_snap()], 0, "en", mode="call"
        ),
        "call_no_shares_zh": _stamped(
            [_open("NVDA", Structure.COVERED_CALL, std, "NVDA-2026-09-11-C-180")],
            [no_shares],
            0,
            "zh",
            mode="call",
        ),
        "call_invented_en": _stamped(
            [_open("NVDA", Structure.COVERED_CALL, std, "NVDA-2026-09-11-C-999")],
            [_call_snap()],
            0,
            "en",
            mode="call",
        ),
    }


def _run(
    snaps: list[TickerSnapshot],
    cash: float,
    settings: Settings,
    *,
    mode: DeskMode = DeskMode.PUT,
) -> DeskRun:
    traced = trace_desk(snaps, [], cash, settings, None)
    snap = snaps[0]
    return DeskRun(
        as_of=snap.as_of,
        fetched_at=snap.fetched_at,
        cash=cash,
        snapshots=snaps,
        events=[],
        desk=traced.output,
        language=settings.output_language,
        mode=mode,
        shares=snap.shares,
        cost_basis=snap.cost_basis,
    )


def _render_cases() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for lang in ("en", "zh"):
        put = Settings(tickers="NVDA", cash=55000, output_language=lang)
        call = Settings(tickers="NVDA", desk_mode="call", shares=300, cost_basis=170, output_language=lang)
        runs = {
            f"put_csp_{lang}": (_run([_snap("NVDA")], 55000, put), DeskRequest(tickers=["NVDA"], cash=55000, language=lang)),
            f"put_two_bucket_{lang}": (
                _run([_two_bucket_snap()], 55000, put),
                DeskRequest(tickers=["NVDA"], cash=55000, language=lang),
            ),
            f"put_spread_{lang}": (
                _run([_spread_snap()], 55000, put),
                DeskRequest(tickers=["NVDA"], cash=55000, language=lang),
            ),
            f"call_cc_{lang}": (
                _run([_call_snap()], 0, call, mode=DeskMode.CALL),
                DeskRequest(mode="call", tickers=["NVDA"], shares=300, cost_basis=170, language=lang),
            ),
        }
        for name, (run, request) in runs.items():
            out[name] = {
                "run": _dump(run),
                "finch": render_run(run, request),
                "markdown": render_markdown(run),
            }
    return out


def _prompt_cases() -> dict[str, str]:
    return {
        "put_single": snapshot_prompt([_snap("NVDA")], [], 55000),
        "put_two_bucket": snapshot_prompt([_two_bucket_snap()], [], 55000),
        "put_spread": snapshot_prompt([_spread_snap()], [], 55000),
        "put_one_contract": snapshot_prompt([_snap("NVDA"), _snap("AMD")], [], 0, one_contract=True),
        "call": snapshot_prompt([_call_snap()], [], 0, mode="call", shares=300, cost_basis=170),
    }


def _replay_cases() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for scenario in scenario_ids():
        for lang in ("en", "zh"):
            events = list(iter_replay(scenario, lang))
            finished = next(e for e in events if e.type == "run_finished")
            run = DeskRun.model_validate(finished.data["run"])
            request = DeskRequest(tickers=["NVDA"], cash=55000, language=lang)
            out[f"{scenario}_{lang}"] = {
                "events": [{"type": e.type, "message": e.message, "data": e.data} for e in events],
                "finch": render_run(run, request),
                "markdown": render_markdown(run),
            }
    return out


def build() -> dict[str, Any]:
    data = {
        "desk": _desk_cases(),
        "render": _render_cases(),
        "prompt": _prompt_cases(),
        "replay": _replay_cases(),
    }
    return json.loads(json.dumps(data, ensure_ascii=False, default=str))


def mismatches(expected: Any, actual: Any, path: str = "$") -> list[str]:
    """Every difference, ignoring only ALLOWED_NEW_KEYS that the baseline lacks."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        found: list[str] = []
        for key, value in expected.items():
            if key not in actual:
                found.append(f"{path}.{key}: missing")
            else:
                found.extend(mismatches(value, actual[key], f"{path}.{key}"))
        for key in actual.keys() - expected.keys():
            if key not in ALLOWED_NEW_KEYS:
                found.append(f"{path}.{key}: unexpected new key")
        return found
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{path}: length {len(expected)} != {len(actual)}"]
        found = []
        for index, (left, right) in enumerate(zip(expected, actual)):
            found.extend(mismatches(left, right, f"{path}[{index}]"))
        return found
    if expected != actual:
        return [f"{path}: {expected!r} != {actual!r}"]
    return []


def main(argv: list[str]) -> int:
    data = build()
    if "--write" in argv:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {BASELINE}")
        return 0
    problems = mismatches(json.loads(BASELINE.read_text(encoding="utf-8")), data)
    print("\n".join(problems[:50]) or "baseline matches")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
