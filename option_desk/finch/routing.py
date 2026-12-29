"""Local routing before the legacy put/call parser. Strategy phrases take precedence."""
import re

from option_desk.general.validation import direction_for
from option_desk.schemas import StrategyKind

PHRASES = {
    "CALENDAR": r"日历价差|calendar[ _-]+spread",
    "DIAGONAL": r"对角价差|diagonal(?:[ _-]+spread)?",
    "PROTECTIVE_PUT": r"保护性(?:看跌期权|\s*put)|protective[ _-]+put",
    "COLLAR": r"领口(?:策略)?|(?<![a-z])collar(?![a-z])",
    "BULL_PUT_SPREAD": r"bull[ _-]+put[ _-]+spread|牛市看跌(?:贷方)?价差",
    "BULL_CALL_SPREAD": r"bull[ _-]+call[ _-]+spread|牛市看涨(?:借方)?价差",
    "BEAR_PUT_SPREAD": r"bear[ _-]+put[ _-]+spread|熊市看跌(?:借方)?价差",
    "BEAR_CALL_SPREAD": r"bear[ _-]+call[ _-]+spread|熊市看涨(?:贷方)?价差",
    "LEAPS_CALL": r"(?:买入?|long |buy )?(?:leaps?[ _-]*calls?|长期看涨期权)",
    "IRON_CONDOR": r"iron[ _-]+condor|铁鹰",
    "IRON_BUTTERFLY": r"iron[ _-]+(?:butterfly|fly)|铁蝶",
    "LONG_STRANGLE": r"(?:(?:buy|long)[ _-]+)?strangle|(?:买入?)?宽跨式?",
    "LONG_STRADDLE": r"(?:(?:buy|long)[ _-]+)?straddle|(?:买入?)?跨式|买入?跨",
    "LONG_CALL": r"(?:long|buy)(?: an?)?[ _-]+calls?|买入?\s*(?:call|看涨期权)",
    "LONG_PUT": r"(?:long|buy)(?: an?)?[ _-]+puts?|买入?\s*(?:put|看跌期权)",
}
DIRECTIONS = {
    "hedge": r"持股保护|保护持仓|保护持股|(?<![a-z])hedge(?![a-z])|protect (?:my )?(?:stock|shares|position)",
    "bullish": r"看涨|看多|bullish",
    "bearish": r"看跌|看空|bearish",
    "neutral": r"震荡|横盘|中性|neutral|range[ -]?bound",
    "volatile": r"赌波动|大幅?波动|双向波动|volatile|large move|big move",
}
UNSUPPORTED = re.compile(r"卖(?:出)?(?:宽)?跨|(?:short|sell)\s+(?:a\s+)?str(?:addle|angle)|"
                         r"(?:反向|卖出?|reverse\s+|sell\s+|short\s+)(?:日历|对角|calendar|diagonal)|裸卖", re.I)
WHEEL = re.compile(r"卖(?:出)?\s*(?:put|call|看跌期权|看涨期权)|备兑|现金担保|(?<![a-z])(?:csp|cc|wheel)(?![a-z])|"
                   r"covered[ -]?call|cash[ -]?secured|sell(?:ing)?\s+(?:a\s+)?(?:put|call)", re.I)
NEGATION = re.compile(r"不要|不想|不做|不买|不看|不要做|排除|(?<![a-z])(?:not|no|avoid|don't)(?![a-z])", re.I)


def signals(text):
    kinds, views = set(), set()
    rest = text
    for name, pattern in PHRASES.items():
        rest, count = re.subn(pattern, " ", rest, flags=re.I)
        if count:
            kind = StrategyKind(name)
            kinds.add(kind)
            if (direction := direction_for(kind)) is not None:
                views.add(direction)
    for direction, pattern in DIRECTIONS.items():
        if re.search(pattern, rest, re.I):
            views.add(direction)
    return kinds, views, rest


_LONG_TERM_LEGS = re.compile(
    r"卖(?:出)?\s*近月?\s*[,，]?\s*买(?:入)?\s*远月?|"
    r"\b(?:sell|short)\s+(?:the\s+)?(?:near|front)(?:[ -]month)?\s*,?\s*(?:and\s+)?"
    r"(?:buy|long)\s+(?:the\s+)?(?:far|back)(?:[ -]month)?\b", re.I)
_REVERSE = re.compile(
    r"(?<![a-z])(?:reverse|short(?![ -]term\b)|sell(?:ing)?)(?![a-z])|反向|做空|卖", re.I)
_CALL = re.compile(r"(?<![a-z])calls?(?![a-z])|认购", re.I)
_PUT = re.compile(r"(?<![a-z])puts?(?![a-z])|认沽", re.I)


def unsupported_variant(kind, direction, text: str) -> bool:
    """Never translate an unsupported leg selection into an unrestricted request."""
    if kind not in ("CALENDAR", "DIAGONAL", "PROTECTIVE_PUT", "COLLAR"):
        return False
    if kind in ("CALENDAR", "DIAGONAL"):
        text = _LONG_TERM_LEGS.sub(" ", text)
    if _REVERSE.search(text):
        return True
    if kind in ("CALENDAR", "DIAGONAL"):
        # Calendars choose the right from the book. Diagonals fix it by view.
        call, put = _CALL.search(text), _PUT.search(text)
        if kind == "CALENDAR":
            return bool(call or put)
        return bool((call and direction != "bullish") or (put and direction != "bearish"))
    return False


def route(text: str) -> str:
    if re.match(r"^\s*(?:什么是|解释一下|科普|what (?:is|are)\b|explain\b)", text, re.I):
        return "guide"
    if UNSUPPORTED.search(text):
        return "unsupported"
    kinds, views, rest = signals(text)
    if len(kinds) == 1 and len(views) <= 1 and unsupported_variant(next(iter(kinds)), next(iter(views), None), text):
        return "unsupported"
    wheel = bool(WHEEL.search(rest))
    if wheel and not kinds and re.search(r"卖(?:出)?\s*看[涨跌]期权", text):
        return "wheel"
    if not kinds and not views:
        if not wheel and re.search(r"财报|earnings|通用策略|general desk", text, re.I):
            return "general"
        return "wheel"
    if wheel or NEGATION.search(text) or len(kinds) > 1 or len(views) > 1:
        return "clarify"
    return "general"


def notice(intent, lang):
    en, zh = {
        "unsupported": ("That structure is not supported.", "暂不支持该结构。"),
        "clarify": ("Please specify one strategy and a single view shared by all tickers.",
                    "请明确一个策略及所有标的共用的一个观点，再提交分析。"),
        "general": ("The general options desk is not enabled here.", "Finch 通用期权分析暂未开放。"),
    }[intent]
    return zh if lang == "zh" else en
