"""Prices one cart against one rule-set version. No database access.

The trace (applied, rejected, reasons) is built here, so the output of a
quote is everything needed to explain it later.
"""
from app.engine.rules import Line, build_application, validate_rule
from app.engine.search import DEFAULT_NODE_CAP, best_combination


def price_cart(lines_in, rules, visit_count=0, blocked_rule_ids=(), version=0, node_cap=DEFAULT_NODE_CAP):
    lines = []
    for i, raw in enumerate(lines_in):
        price = raw["price"]
        if not isinstance(price, int) or isinstance(price, bool) or price < 0:
            raise ValueError(f"line {i}: price must be a non-negative integer (minor units)")
        lines.append(Line(index=i, sku=raw["sku"], category=raw["category"], price=price))

    for r in rules:
        validate_rule(r)
    ordered = sorted(rules, key=lambda r: (-r["priority"], r["id"]))

    blocked = set(blocked_rule_ids)
    reasons = {}
    apps = []
    for r in ordered:
        if r["id"] in blocked:
            reasons[r["id"]] = "customer_limit_reached"
            continue
        app = build_application(r, lines, visit_count)
        if app is None:
            reasons[r["id"]] = "not_applicable"
        else:
            apps.append(app)

    result = best_combination(apps, node_cap)
    chosen = result.chosen
    chosen_ids = {a.rule_id for a in chosen}
    unit_owner = {u: a.rule_id for a in chosen for u in a.units}
    group_owner = {a.group: a.rule_id for a in chosen if a.group is not None}

    for a in apps:
        if a.rule_id in chosen_ids:
            continue
        if a.group is not None and a.group in group_owner:
            reasons[a.rule_id] = f"exclusive_with:{group_owner[a.group]}"
        else:
            clash = next((unit_owner[u] for u in a.units if u in unit_owner), None)
            reasons[a.rule_id] = f"unit_conflict:{clash}" if clash else "worse_total"

    discounts = [0] * len(lines)
    for a in chosen:
        for idx, amount in a.per_line:
            discounts[idx] += amount
    total_discount = sum(discounts)
    if total_discount != sum(a.saving for a in chosen):
        raise RuntimeError("line allocations do not sum to the total discount")
    subtotal = sum(l.price for l in lines)

    applied = [
        {"rule": a.rule_id, "units": list(a.units), "saving": a.saving}
        for a in sorted(chosen, key=lambda a: (-a.priority, a.rule_id))
    ]
    rejected = [
        {"rule": r["id"], "reason": reasons[r["id"]]} for r in ordered if r["id"] in reasons
    ]
    return {
        "version": version,
        "subtotal": subtotal,
        "total_minor": subtotal - total_discount,
        "lines": [
            {
                "index": l.index,
                "price": l.price,
                "discount": discounts[l.index],
                "final": l.price - discounts[l.index],
            }
            for l in lines
        ],
        "applied": applied,
        "rejected": rejected,
        "search_truncated": result.truncated,
    }
