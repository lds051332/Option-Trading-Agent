from collections import Counter
from datetime import timedelta

import pytest

from option_desk.general.books import ExpiryBooks
from option_desk.schemas import IvSource, QuoteSource
from tests.phase2_general_vectors import AS_OF, ROWS, fixed_quote

FRONT = AS_OF + timedelta(days=21)
BACK = AS_OF + timedelta(days=63)


def pair(expiry, strike=100, ticker="XYZ"):
    iv = .45 if expiry == FRONT else .30
    return [fixed_quote(r, expiry=expiry, ticker=ticker, strike=strike,
                        contract_id=f"{ticker}-{expiry}-{strike}-{r.right}",
                        iv=iv + (.02 if r.right == "C" else -.02)) for r in ROWS[3:5]]


def test_one_book_per_expiry_per_screen_and_iv_ratio():
    requests = Counter()

    def load(expiry):
        requests[expiry] += 1
        return pair(expiry)

    for run in (1, 2):
        books = ExpiryBooks("XYZ", AS_OF, load)
        books.load(None)
        books.load(FRONT)
        term = books.term_structure(FRONT, BACK, 100)
        assert term == books.term_structure(FRONT, BACK, 100)
        assert (term.strike, term.front_expiry, term.back_expiry) == (100, FRONT, BACK)
        assert (term.front_iv, term.back_iv, term.ratio) == pytest.approx((.45, .30, 1.5))
        assert requests == Counter({FRONT: run, BACK: run})


def test_failed_month_does_not_pollute_other_expiries_or_later_screens():
    attempts = []

    def load(expiry):
        attempts.append(expiry)
        if expiry == BACK and attempts.count(BACK) == 1:
            raise TimeoutError
        return pair(expiry)

    books = ExpiryBooks("XYZ", AS_OF, load)
    assert books.term_structure(FRONT, BACK, 100) is None
    assert books.load(BACK) == [] and books.load(FRONT) == pair(FRONT)
    assert books.failed == {BACK} and attempts == [FRONT, BACK]
    assert ExpiryBooks("XYZ", AS_OF, load).term_structure(FRONT, BACK, 100) is not None


@pytest.mark.parametrize("change", [
    {"bid": 0}, {"mid": 10}, {"ask": .01}, {"quote_source": QuoteSource.LAST},
    {"iv_source": IvSource.FLOORED}, {"ticker": "OTHER"}, {"dte": 42}, {"expiry": FRONT},
    {"contract_id": ""}, {"contract_id": pair(FRONT)[0].contract_id},
    {"strike": 105}, {"iv": float("nan")}, {"iv": 0}, {"right": None},
])
def test_require_four_distinct_usable_quotes_at_one_strike(change):
    chains = {exp: pair(exp) for exp in (FRONT, BACK)}
    chains[BACK][0] = chains[BACK][0].model_copy(update=change)
    assert ExpiryBooks("XYZ", AS_OF, chains.get).term_structure(FRONT, BACK, 100) is None


def test_same_strike_nearest_spot_stable_tie_and_liquidity():
    chains = {exp: [*pair(exp, 98), *pair(exp, 102)] for exp in (FRONT, BACK)}
    chains[FRONT].extend(pair(FRONT))  # No matching back-month strike.
    worse = chains[BACK][0].model_copy(update={"iv": .9, "open_interest": 1, "contract_id": "worse"})
    chains[BACK].append(worse)
    for reversed_rows in (True, False):
        books = ExpiryBooks("XYZ", AS_OF, lambda exp: chains[exp][::-1] if reversed_rows else chains[exp])
        term = books.term_structure(FRONT, BACK, 100)
        assert term.strike == 98 and term.ratio == pytest.approx(1.5)
        assert books.term_structure(FRONT, BACK, 101).strike == 102


@pytest.mark.parametrize("start,end,spot", [(AS_OF, BACK, 100), (BACK, FRONT, 100), (FRONT, FRONT, 100),
                                           (FRONT, BACK, 0), (FRONT, BACK, float("nan"))])
def test_invalid_pair_never_loads_a_chain(start, end, spot):
    books = ExpiryBooks("XYZ", AS_OF, lambda _: pytest.fail("unexpected chain request"))
    assert books.term_structure(start, end, spot) is None
