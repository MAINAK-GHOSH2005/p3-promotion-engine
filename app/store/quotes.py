"""Quotes: price a cart under the active version, save it, and replay it later."""
import uuid

from psycopg.types.json import Jsonb

from app.engine.pricing import price_cart
from app.store.claims import blocked_offers
from app.store.versions import active_version, load_rules


def create_quote(conn, lines, customer_id=None, visit_count=0):
    version = active_version(conn)
    if version is None:
        raise RuntimeError("no active rule-set version")
    blocked = sorted(blocked_offers(conn, customer_id)) if customer_id else []
    rules = load_rules(conn, version)
    result = price_cart(
        lines, rules, visit_count=visit_count, blocked_rule_ids=blocked, version=version
    )
    cart = {"lines": lines, "visit_count": visit_count, "blocked": blocked}
    quote_id = uuid.uuid4()
    with conn.transaction():
        conn.execute(
            """INSERT INTO quote (id, version, cart, total_minor, trace)
               VALUES (%s, %s, %s, %s, %s)""",
            (quote_id, version, Jsonb(cart), result["total_minor"], Jsonb(result)),
        )
    return quote_id, result


def replay(conn, quote_id):
    """Reprice a saved quote under the version it was made with."""
    row = conn.execute(
        "SELECT version, cart, trace FROM quote WHERE id = %s", (quote_id,)
    ).fetchone()
    if row is None:
        return None
    version, cart, stored = row
    rules = load_rules(conn, version)
    fresh = price_cart(
        cart["lines"], rules,
        visit_count=cart["visit_count"],
        blocked_rule_ids=cart["blocked"],
        version=version,
    )
    return {"match": fresh == stored, "stored": stored, "repriced": fresh}
