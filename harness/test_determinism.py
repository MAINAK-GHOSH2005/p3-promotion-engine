import json
import pathlib

import pytest

from app.engine.pricing import price_cart

CASES = json.loads((pathlib.Path(__file__).parent / "golden" / "carts.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_same_cart_same_trace_1000_times(case):
    first = None
    for _ in range(1000):
        out = json.dumps(
            price_cart(case["lines"], case["rules"],
                       visit_count=case.get("visit_count", 0),
                       blocked_rule_ids=case.get("blocked", [])),
            sort_keys=True,
        )
        if first is None:
            first = out
        assert out == first
