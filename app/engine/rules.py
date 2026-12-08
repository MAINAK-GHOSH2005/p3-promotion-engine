"""Rule types and the builder that turns one rule into one candidate application.

Each rule produces at most one application against a given cart. An
application says which line units it claims, how much it saves, and how
that saving is split across lines. Pure Python, no database access.
"""
from dataclasses import dataclass
from typing import Optional

from app.engine.spread import largest_remainder

RULE_TYPES = {"percent_off", "fixed_off", "buy_x_get_y", "bundle", "order_threshold", "nth_visit"}


@dataclass(frozen=True)
class Line:
    index: int
    sku: str
    category: str
    price: int


@dataclass(frozen=True)
class Application:
    rule_id: str
    priority: int
    group: Optional[str]
    units: tuple       # line indexes this rule claims
    saving: int        # total minor units saved
    per_line: tuple    # (line index, saving) pairs


def validate_rule(rule):
    for key in ("id", "type", "priority"):
        if key not in rule:
            raise ValueError(f"rule is missing '{key}': {rule}")
    if rule["type"] not in RULE_TYPES:
        raise ValueError(f"unknown rule type: {rule['type']}")
    if not isinstance(rule["priority"], int) or isinstance(rule["priority"], bool):
        raise ValueError("priority must be an integer")


def _matches(line, scope):
    if "sku" in scope:
        return line.sku == scope["sku"]
    return line.category == scope["category"]


def _spread(claimed, saving):
    parts = largest_remainder(saving, [l.price for l in claimed])
    return {l.index: p for l, p in zip(claimed, parts)}


def build_application(rule, lines, visit_count=0):
    rtype = rule["type"]
    claimed = []
    shares = {}

    if rtype == "percent_off":
        claimed = [l for l in lines if _matches(l, rule["scope"])]
        shares = {l.index: l.price * rule["percent"] // 100 for l in claimed}

    elif rtype == "fixed_off":
        claimed = [l for l in lines if _matches(l, rule["scope"])]
        shares = {l.index: min(rule["amount"], l.price) for l in claimed}

    elif rtype == "buy_x_get_y":
        buy, get = rule["buy"], rule["get"]
        triggers = [l for l in lines if _matches(l, buy["scope"])][: buy["qty"]]
        if len(triggers) < buy["qty"]:
            return None
        used = {l.index for l in triggers}
        pool = [l for l in lines if l.index not in used and _matches(l, get["scope"])]
        if len(pool) < get["qty"]:
            return None
        free = sorted(pool, key=lambda l: (l.price, l.index))[: get["qty"]]
        claimed = triggers + free
        shares = {l.index: l.price for l in free}

    elif rtype == "bundle":
        chosen, taken = [], set()
        for sku in rule["skus"]:
            found = next((l for l in lines if l.sku == sku and l.index not in taken), None)
            if found is None:
                return None
            taken.add(found.index)
            chosen.append(found)
        chosen.sort(key=lambda l: l.index)
        saving = sum(l.price for l in chosen) - rule["price"]
        if saving <= 0:
            return None
        claimed = chosen
        shares = _spread(chosen, saving)

    elif rtype == "order_threshold":
        subtotal = sum(l.price for l in lines)
        if subtotal < rule["min_subtotal"]:
            return None
        claimed = list(lines)
        shares = _spread(claimed, min(rule["amount"], subtotal))

    elif rtype == "nth_visit":
        if visit_count != rule["visit"]:
            return None
        subtotal = sum(l.price for l in lines)
        claimed = list(lines)
        shares = _spread(claimed, subtotal * rule["percent"] // 100)

    saving = sum(shares.values())
    if not claimed or saving <= 0:
        return None
    return Application(
        rule_id=rule["id"],
        priority=rule["priority"],
        group=rule.get("group"),
        units=tuple(sorted(l.index for l in claimed)),
        saving=saving,
        per_line=tuple(sorted((i, v) for i, v in shares.items() if v > 0)),
    )
