import json

from tests.wheel_baseline import BASELINE, build, mismatches


def test_wheel_outputs_match_frozen_baseline():
    expected = json.loads(BASELINE.read_text(encoding="utf-8"))
    problems = mismatches(expected, build())
    assert not problems, "\n".join(problems[:30])


def test_baseline_ignores_only_whitelisted_additions():
    assert mismatches({"a": 1}, {"a": 1, "candidate_id": "x"}) == []
    assert mismatches({"a": 1}, {"a": 1, "extra": 2}) == ["$.extra: unexpected new key"]
    assert mismatches({"a": [1.0]}, {"a": [1.01]}) == ["$.a[0]: 1.0 != 1.01"]
