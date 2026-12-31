"""Lightweight relevance checks for General's five research queries only."""
from dataclasses import dataclass
import re

# A headline may use the issuer name instead of its ticker. Symbols outside
# this small display-name vocabulary still qualify by their exact ticker.
_ALIASES = {
    "AAPL": "Apple", "AMD": "Advanced Micro Devices", "AMZN": "Amazon",
    "AVGO": "Broadcom", "COIN": "Coinbase", "GOOGL": "Alphabet", "GOOG": "Alphabet",
    "HOOD": "Robinhood", "MSFT": "Microsoft", "NFLX": "Netflix", "NVDA": "Nvidia",
    "PLTR": "Palantir", "SNDK": "Sandisk", "SPY": "SPDR S&P 500", "TSLA": "Tesla",
}
# Industry risks and macro releases can affect the whole portfolio. For
# guidance, litigation and earnings, also require an issuer in the excerpt.
_TERMS = {
    "export": r"export(?:s|ing)?|BIS|bureau of industry|chip (?:curbs?|bans?|restrictions?)|china.{0,35}(?:curbs?|restrictions?|sanctions?|chips?)",
    "cloud": r"azure|hyperscalers?|capex|capital (?:spending|expenditures?)|(?:cloud|data center|AI).{0,35}(?:spend\w*|invest\w*|budgets?)",
    "legal": r"antitrust|anti-trust|DOJ|justice department|department of justice|lawsuits?|sue[sd]?|suits?|litigation|class action|arbitrat\w*|guidance",
    "macro": r"FOMC|CPI|NFP|PCE|federal reserve|Fed (?:meeting|rate|decision)|consumer price\w*|non[- ]?farm|personal consumption expenditures",
    "earnings": r"earnings|EPS|results|profits?|revenues?|quarterly|unexpected|surpris\w*|announc\w*|warning|shocks?",
}
_PATTERNS = {name: re.compile(rf"\b(?:{terms})\b", re.I) for name, terms in _TERMS.items()}
_WINDOW = r"from \d{4}-\d\d-\d\d through \d{4}-\d\d-\d\d"
_PREFIX = re.compile(r"([A-Z][A-Z0-9.-]*(?: OR [A-Z][A-Z0-9.-]*)*) (.+) (" + _WINDOW + r")")


@dataclass(frozen=True)
class Topic:
    kind: str
    symbols: tuple[str, ...]
    phrase: str

    def matches(self, title: str, snippet: str) -> bool:
        text = f"{title} {snippet}"
        if not _PATTERNS[self.kind].search(text):
            return False
        if self.kind not in ("legal", "earnings"):
            return True
        for symbol in self.symbols:
            if re.search(rf"(?<![\w.-]){re.escape(symbol)}(?![\w-])", text):
                return True
            alias = _ALIASES.get(symbol)
            if alias and re.search(rf"\b{re.escape(alias)}\b", text, re.I):
                return True
        return False


def general_topic(query: str) -> Topic | None:
    if re.fullmatch(_WINDOW + r" FOMC OR CPI OR NFP OR PCE market impact \d{4}-\d\d-\d\d", query):
        return Topic("macro", (), query)
    if not (match := _PREFIX.fullmatch(query)):
        return None
    names, body, window = match.groups()
    kind = {
        "export control OR BIS OR TSMC OR NVIDIA China restriction": "export",
        "Azure OR hyperscaler AI capex cut OR cloud spending": "cloud",
        "antitrust OR DOJ OR lawsuit OR guidance cut": "legal",
        "earnings OR unexpected news": "earnings",
    }.get(body)
    if not kind:
        return None
    symbols = tuple(names.split(" OR "))
    # Otherwise "ticker antitrust OR DOJ ..." can return only unrelated
    # DOJ cases. Keep all terms, both endpoints and the original cache identity.
    if kind == "legal" and len(symbols) == 1:
        query = " OR ".join(f"{names} {term}" for term in body.split(" OR ")) + " " + window
    return Topic(kind, symbols, query)
