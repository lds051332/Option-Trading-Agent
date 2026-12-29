import csv
from datetime import datetime

import pytest

from scripts.general_g1_preflight import CASES, TEMPLATE, session_at, timing_status


def test_blank_template_never_qualifies():
    with TEMPLATE.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [(r["case"], r["cache"]) for r in rows] == [(c, m) for c in CASES for m in ("cold", "warm")]
    assert all(timing_status(r) == "missing_live_sample" for r in rows)


@pytest.mark.parametrize("now,start,end", [
    ("2026-12-24T13:00:00-05:00", "2026-12-28T09:30:00-05:00", 16),
    ("2026-12-24T10:00:00-05:00", "2026-12-24T09:30:00-05:00", 13),
    ("2026-07-01T14:00:00+00:00", "2026-07-01T09:30:00-04:00", 16),
])
def test_schedule(now, start, end):
    opening, closing = session_at(datetime.fromisoformat(now))
    assert opening.isoformat() == start and closing.hour == end


@pytest.mark.parametrize("changes,expected", [
    ({}, "within_30s"), ({"total_ms": "30000.01"}, "over_30s"),
    ({"started": "2026-12-24T12:59:40-05:00"}, "outside_session"),
    ({"started": "2026-12-25T10:00:00-05:00"}, "outside_session"),
    ({"started": "2026-12-24T10:00:00"}, "invalid_record"),
    ({"total_ms": "NaN"}, "invalid_time"), ({"source": "fixture"}, "missing_live_sample"),
    ({"eligible_count": "0"}, "missing_quotes_or_candidates"),
    ({"two_sided": "no"}, "missing_quotes_or_candidates"),
    ({"expiry": "2027-01-05"}, "unverified_event"),
    ({"classifier": "cached"}, "incomplete_pipeline"),
    ({"cache": "warm", "classifier": "cached"}, "within_30s"),
    ({"desk": "heuristic"}, "incomplete_pipeline"),
    ({"degraded": "yes"}, "incomplete_pipeline"),
])
def test_synthetic_timing_records(changes, expected):
    row = dict(case="earnings", cache="cold", source="live", started="2026-12-24T10:00:00-05:00",
               ticker="XYZ", total_ms="30000", two_sided="yes", eligible_count="1", event_source="calendar",
               event_start="2027-01-03", event_end="2027-01-05", expiry="2027-01-08", search="live",
               classifier="live", desk="live", degraded="no")
    assert timing_status(row | changes) == expected
