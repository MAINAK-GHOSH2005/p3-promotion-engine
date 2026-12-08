"""Print each golden case: input, engine output, and why the winning offers were chosen.

Run from the repo root:  python3 -m harness.explain
Or to show one case:      python3 -m harness.explain pdf_shirts_cap_greedy_trap
"""
import json
import pathlib
import sys

from app.engine.pricing import price_cart

CASES = json.loads((pathlib.Path(__file__).parent / "golden" / "carts.json").read_text())


def fmt(minor):
    return f"${minor // 100}.{minor % 100:02d}"


def show(case):
    print("=" * 78)
    print(f"CASE: {case['name']}")
    print("-" * 78)
    print("INPUT")
    for i, l in enumerate(case["lines"]):
        print(f"  line {i}: {l['sku']:<8} category={l['category']:<8} price={fmt(l['price'])}")
    for r in case["rules"]:
        body = {k: v for k, v in r.items() if k not in ("id", "type", "priority")}
        print(f"  rule {r['id']}: type={r['type']} priority={r['priority']} {json.dumps(body)}")
    if case.get("visit_count"):
        print(f"  visit_count={case['visit_count']}")
    if case.get("blocked"):
        print(f"  blocked (30-day limit): {case['blocked']}")

    out = price_cart(
        case["lines"], case["rules"],
        visit_count=case.get("visit_count", 0),
        blocked_rule_ids=case.get("blocked", []),
    )
    print("OUTPUT")
    print(f"  subtotal: {fmt(out['subtotal'])}")
    print(f"  total:    {fmt(out['total_minor'])}")
    print(f"  applied:  {[a['rule'] for a in out['applied']] or 'none'}")
    for a in out["applied"]:
        print(f"    {a['rule']} saves {fmt(a['saving'])} on lines {a['units']}")
    for r in out["rejected"]:
        print(f"  rejected: {r['rule']} -> {r['reason']}")
    print("  final price per line: " + ", ".join(fmt(l["final"]) for l in out["lines"]))

    print("WHY")
    print("  " + case.get("hand_working", "(no note)"))
    print()


if __name__ == "__main__":
    wanted = sys.argv[1:]
    for case in CASES:
        if not wanted or case["name"] in wanted:
            show(case)
