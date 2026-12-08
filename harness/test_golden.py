import json
import pathlib

import pytest

from app.engine.pricing import price_cart

CASES = json.loads((pathlib.Path(__file__).parent / "golden" / "carts.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_golden(case):
    out = price_cart(
        case["lines"],
        case["rules"],
        visit_count=case.get("visit_count", 0),
        blocked_rule_ids=case.get("blocked", []),
    )
    assert out["total_minor"] == case["expected_total"]
    assert sorted(a["rule"] for a in out["applied"]) == sorted(case["expected_applied"])
    assert out["search_truncated"] is False
    if "expected_line_finals" in case:
        assert [l["final"] for l in out["lines"]] == case["expected_line_finals"]
    if "expected_rejected" in case:
        got = {r["rule"]: r["reason"] for r in out["rejected"]}
        for rule_id, reason in case["expected_rejected"].items():
            assert got[rule_id] == reason
