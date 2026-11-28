import pytest
from pydantic import ValidationError

from option_desk.config import Settings, apply_run_overrides
from option_desk.schemas import DeskLLMDecision, DeskMode, TradeView, ViewDirection


def test_general_view_round_trip_and_isolated_run_settings():
    settings = Settings(_env_file=None, desk_mode="put")
    view = TradeView(direction="bearish", cash=5000, risk_budget=600, target_price=90)
    assert TradeView.model_validate_json(view.model_dump_json()) == view
    assert view.direction is ViewDirection.BEARISH
    opts = apply_run_overrides(settings, desk_mode=" GENERAL ", trade_view=view)
    assert opts.trade_view == view and opts.desk_mode == DeskMode.GENERAL.value
    assert settings.trade_view is None and settings.desk_mode == "put"
    assert "candidate_id" not in DeskLLMDecision.model_fields


def test_general_feature_flag_and_unknown_mode(monkeypatch):
    monkeypatch.delenv("OPTION_DESK_GENERAL", raising=False)
    assert not Settings(_env_file=None).general_enabled
    monkeypatch.setenv("OPTION_DESK_GENERAL", "on")
    assert Settings(_env_file=None, desk_mode="general").general_enabled
    with pytest.raises(ValidationError):
        Settings(_env_file=None, desk_mode="typo")


@pytest.mark.parametrize("field,value", [("cash", float("inf")), ("risk_budget", float("nan")), ("target_price", 0)])
def test_general_nonfinite_or_nonpositive_money_is_rejected(field, value):
    args = dict(direction="bullish", cash=5000, risk_budget=1000)
    with pytest.raises(ValidationError):
        TradeView.model_validate({**args, field: value})
