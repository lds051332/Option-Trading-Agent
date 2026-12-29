"""Shared input boundary. Codes are ordered by form field, independent of locale."""
import re
import sys

from option_desk.general.profiles import MAX_GENERAL_TICKERS, PROFILES
from option_desk.schemas import Holding, StrategyKind, TradeView, ViewDirection


class GeneralInputError(ValueError):
    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__(", ".join(errors.values()))


def direction_for(kind: StrategyKind) -> ViewDirection | None:
    if kind in (StrategyKind.COLLAR, StrategyKind.PROTECTIVE_PUT):
        return ViewDirection.HEDGE
    if kind == StrategyKind.CALENDAR:
        return ViewDirection.NEUTRAL
    profile = PROFILES.get(kind)
    return profile.direction if profile else None


def _number(value: object) -> bool:
    return type(value) in (float, int) and abs(value) <= sys.float_info.max


def validate_general_request(
    *, tickers=None, direction=None, cash=None, risk_budget=None, target_price=None,
    require_earnings=False, requested_kind=None, holdings=None,
) -> tuple[list[str], TradeView]:
    errors = {}
    symbols = []
    if isinstance(tickers, (tuple, list)):
        for item in tickers:
            if not isinstance(item, str):
                errors["tickers"] = "invalid_ticker"
                break
            symbol = item.strip().upper()
            if not symbol:
                continue
            if not re.fullmatch(r"[A-Z][A-Z.]{0,9}", symbol):
                errors["tickers"] = "invalid_ticker"
                break
            if symbol not in symbols:
                symbols.append(symbol)
    if not symbols:
        errors.setdefault("tickers", "need_ticker")
    elif len(symbols) > MAX_GENERAL_TICKERS:
        errors["tickers"] = "too_many_tickers"

    if direction is None:
        errors["direction"] = "direction_required"
    elif direction not in ("bullish", "bearish", "neutral", "volatile", "hedge"):
        errors["direction"] = "direction_unsupported"
    positions = {}
    if direction == "hedge":
        if not isinstance(holdings, dict) or set(holdings) != set(symbols) or not symbols:
            errors["holdings"] = "holdings_invalid"
        else:
            try:
                positions = {sym: Holding.model_validate(holdings[sym]) for sym in symbols}
            except ValueError:
                errors["holdings"] = "holdings_invalid"
    elif holdings is not None and holdings != {}:
        errors["holdings"] = "holdings_invalid"
    if not _number(cash) or not 1000 <= cash <= 10_000_000:
        errors["cash"] = "cash_range"
    if (not _number(risk_budget) or not 100 <= risk_budget <= 10_000_000
            or ("cash" not in errors and risk_budget > cash)):
        errors["risk_budget"] = "budget_range"
    if target_price is not None:
        if len(symbols) != 1 or direction not in ("bullish", "bearish"):
            errors["target_price"] = "single_target"
        elif not _number(target_price) or target_price <= 0:
            errors["target_price"] = "target_range"
    if type(require_earnings) is not bool or (require_earnings and direction != "volatile"):
        errors["require_earnings"] = "earnings_invalid"
    if requested_kind is not None:
        try:
            expected = direction_for(StrategyKind(requested_kind))
        except (ValueError, TypeError):
            expected = None
        if requested_kind == StrategyKind.DIAGONAL and direction in ("bullish", "bearish"):
            expected = direction
        if expected is None or expected != direction:
            errors["requested_kind"] = "kind_invalid"
    if errors:
        raise GeneralInputError(errors)
    return symbols, TradeView(direction=direction, cash=cash, risk_budget=risk_budget,
                              target_price=target_price, require_earnings=require_earnings,
                              requested_kind=requested_kind, holdings=positions)


def validate_view(tickers: list[str], view: TradeView) -> tuple[list[str], TradeView]:
    return validate_general_request(tickers=tickers, **{
        key: getattr(view, key) for key in TradeView.model_fields
    })
