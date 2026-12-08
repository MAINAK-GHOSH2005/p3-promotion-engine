from hypothesis import given, strategies as st

from app.engine.spread import largest_remainder


@given(
    total=st.integers(min_value=0, max_value=10**9),
    weights=st.lists(st.integers(min_value=0, max_value=10**6), min_size=1, max_size=30)
        .filter(lambda w: sum(w) > 0),
)
def test_split_sums_exactly_and_is_fair(total, weights):
    parts = largest_remainder(total, weights)
    s = sum(weights)
    assert len(parts) == len(weights)
    assert sum(parts) == total
    assert all(p >= 0 for p in parts)
    # Each part is within one minor unit of its exact share: |p*s - total*w| < s
    for p, w in zip(parts, weights):
        assert abs(p * s - total * w) < s


def test_worked_example_ties_go_to_last_line():
    assert largest_remainder(1000, [1000, 1000, 1000]) == [333, 333, 334]
