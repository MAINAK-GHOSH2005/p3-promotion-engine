"""Once-per-30-days offer claims.

A claim is HELD while an order is being checked out, CONFIRMED when the
order completes, or RELEASED when it is abandoned or the hold expires.

Redeeming takes a Postgres advisory lock keyed on (customer, offer), so
concurrent requests for the same pair queue up and the second one sees the
first one's claim. The partial unique index is a backup if the lock logic
has a bug. The 30-day window is checked in the query, because an index
cannot express a rolling window.
"""
import uuid

HOLD_MINUTES = 15
WINDOW_DAYS = 30


def _lock(conn, customer_id, offer_id):
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (f"{customer_id}|{offer_id}",),
    )


def _release_expired(conn, customer_id, offer_id):
    conn.execute(
        """UPDATE offer_claim SET status = 'RELEASED'
           WHERE customer_id = %s AND offer_id = %s
             AND status = 'HELD' AND expires_at < now()""",
        (customer_id, offer_id),
    )


def blocked_offers(conn, customer_id):
    """Offer IDs this customer cannot use right now."""
    rows = conn.execute(
        """SELECT DISTINCT offer_id FROM offer_claim
           WHERE customer_id = %s AND (
               (status = 'HELD' AND expires_at >= now())
            OR (status = 'CONFIRMED' AND created_at > now() - make_interval(days => %s))
           )""",
        (customer_id, WINDOW_DAYS),
    ).fetchall()
    return {r[0] for r in rows}


def hold(conn, customer_id, offer_id, quote_id=None):
    """Reserve the offer. Returns the claim ID, or None if the customer already has it."""
    with conn.transaction():
        _lock(conn, customer_id, offer_id)
        _release_expired(conn, customer_id, offer_id)
        taken = conn.execute(
            """SELECT 1 FROM offer_claim
               WHERE customer_id = %s AND offer_id = %s AND (
                   (status = 'HELD')
                OR (status = 'CONFIRMED' AND created_at > now() - make_interval(days => %s))
               ) LIMIT 1""",
            (customer_id, offer_id, WINDOW_DAYS),
        ).fetchone()
        if taken is not None:
            return None
        claim_id = uuid.uuid4()
        conn.execute(
            """INSERT INTO offer_claim (id, customer_id, offer_id, status, quote_id, expires_at)
               VALUES (%s, %s, %s, 'HELD', %s, now() + make_interval(mins => %s))""",
            (claim_id, customer_id, offer_id, quote_id, HOLD_MINUTES),
        )
    return claim_id


def confirm(conn, claim_id):
    """Turn a live hold into a confirmed claim. Returns False if the hold expired or is gone."""
    with conn.transaction():
        cur = conn.execute(
            """UPDATE offer_claim SET status = 'CONFIRMED', expires_at = NULL
               WHERE id = %s AND status = 'HELD' AND expires_at >= now()""",
            (claim_id,),
        )
        return cur.rowcount == 1


def release(conn, claim_id):
    """Free a hold, for example when the order is abandoned."""
    with conn.transaction():
        cur = conn.execute(
            "UPDATE offer_claim SET status = 'RELEASED' WHERE id = %s AND status = 'HELD'",
            (claim_id,),
        )
        return cur.rowcount == 1
