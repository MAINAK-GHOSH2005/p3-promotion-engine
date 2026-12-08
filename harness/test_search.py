"""Search correctness and latency guard.

- Against brute force: on random small sets, the branch-and-bound answer must
  equal the best of every compatible subset, including the tie-break.
- Latency guard: the node cap bounds the work on a heavily overlapping cart.
"""
import random

from app.engine.rules import Application, Line, build_application
from app.engine.search import DEFAULT_NODE_CAP, best_combination


def _key(chosen):
    return (
        -sum(a.saving for a in chosen),
        -sum(a.priority for a in chosen),
        tuple(sorted(a.rule_id for a in chosen)),
    )


def _brute_force(apps):
    best = None
    n = len(apps)
    for mask in range(1 << n):
        pick = [apps[i] for i in range(n) if mask >> i & 1]
        units, groups, ok = set(), set(), True
        for a in pick:
            if a.group is not None and a.group in groups:
                ok = False
                break
            if units & set(a.units):
                ok = False
                break
            units |= set(a.units)
            if a.group is not None:
                groups.add(a.group)
        if ok:
            k = _key(pick)
            if best is None or k < best:
                best = k
    return best


def _random_apps(rng, n):
    apps = []
    for i in range(n):
        units = tuple(sorted(rng.sample(range(6), rng.randrange(1, 4))))
        group = rng.choice([None, None, "g1", "g2"])
        apps.append(Application(
            rule_id=f"r{i:02d}",
            priority=rng.randrange(1, 4),
            group=group,
            units=units,
            saving=rng.randrange(1, 6) * 100,
            per_line=(),
        ))
    return apps


def test_matches_brute_force_on_random_sets():
    rng = random.Random(2024)
    for _ in range(300):
        apps = _random_apps(rng, rng.randrange(1, 9))
        res = best_combination(apps)
        assert res.truncated is False
        assert _key(res.chosen) == _brute_force(apps)


def test_realistic_workload_is_exact_and_small():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).parent))
    from load import build_workload

    rules, lines = build_workload()
    L = [Line(i, l["sku"], l["category"], l["price"]) for i, l in enumerate(lines)]
    apps = [a for a in (build_application(r, L) for r in rules) if a]
    res = best_combination(apps)
    assert res.truncated is False
    assert res.nodes < 5_000


def test_overlapping_cart_respects_node_cap():
    rng = random.Random(7)
    cats = [f"c{i}" for i in range(4)]
    lines = [Line(i, f"s{i}", cats[i % 4], rng.randrange(500, 5000)) for i in range(30)]
    rules = []
    for i in range(160):
        rules.append({"id": f"R{i:03d}", "type": "percent_off", "priority": rng.randrange(1, 10),
                      "scope": {"category": cats[i % 4]}, "percent": rng.randrange(5, 40)})
    apps = [a for a in (build_application(r, lines) for r in rules) if a]
    res = best_combination(apps)
    # The counter also rises while the stack unwinds after the cap, by at most one per candidate.
    assert res.nodes <= DEFAULT_NODE_CAP + len(apps)
    assert res.truncated is True
