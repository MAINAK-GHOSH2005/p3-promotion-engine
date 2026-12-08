"""Database tests. They need DATABASE_URL, and are skipped without it."""
import os
import threading
import uuid

import psycopg
import pytest

from app.store import claims, db, quotes, versions

URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DATABASE_URL not set")

RULE = {"id": "P", "type": "percent_off", "priority": 5, "scope": {"sku": "a"}, "percent": 10}
LINES = [{"sku": "a", "category": "c", "price": 1000}]


@pytest.fixture
def conn():
    c = db.connect()
    db.init_schema(c)
    c.execute("TRUNCATE quote, offer_claim, publish_event, active_version, "
              "rule_set_version RESTART IDENTITY CASCADE")
    c.commit()
    yield c
    c.close()


def test_publish_moves_active_pointer(conn):
    v1 = versions.create_version(conn, [RULE]); conn.commit()
    assert versions.active_version(conn) is None
    versions.publish_version(conn, v1); conn.commit()
    assert versions.active_version(conn) == v1

    v2 = versions.create_version(conn, [dict(RULE, percent=20)]); conn.commit()
    assert versions.active_version(conn) == v1      # creating does not publish
    versions.publish_version(conn, v2); conn.commit()
    assert versions.active_version(conn) == v2


def test_replay_matches_after_new_version_is_published(conn):
    v1 = versions.create_version(conn, [RULE]); conn.commit()
    versions.publish_version(conn, v1); conn.commit()
    quote_id, result = quotes.create_quote(conn, LINES); conn.commit()
    assert result["total_minor"] == 900

    v2 = versions.create_version(conn, [dict(RULE, percent=50)]); conn.commit()
    versions.publish_version(conn, v2); conn.commit()

    out = quotes.replay(conn, quote_id); conn.commit()
    assert out["match"] is True
    assert out["repriced"]["total_minor"] == 900


def test_second_hold_refused_until_release(conn):
    first = claims.hold(conn, "cust1", "P"); conn.commit()
    assert first is not None
    assert claims.hold(conn, "cust1", "P") is None; conn.commit()
    assert claims.release(conn, first); conn.commit()
    assert claims.hold(conn, "cust1", "P") is not None; conn.commit()


def test_expired_hold_frees_the_offer(conn):
    first = claims.hold(conn, "cust2", "P"); conn.commit()
    conn.execute("UPDATE offer_claim SET expires_at = now() - interval '1 minute' WHERE id = %s",
                 (first,))
    conn.commit()
    assert claims.hold(conn, "cust2", "P") is not None; conn.commit()


def test_confirmed_claim_blocks_for_30_days(conn):
    cid = claims.hold(conn, "cust3", "P"); conn.commit()
    assert claims.confirm(conn, cid); conn.commit()
    assert claims.hold(conn, "cust3", "P") is None; conn.commit()
    assert "P" in claims.blocked_offers(conn, "cust3"); conn.commit()

    conn.execute("UPDATE offer_claim SET created_at = now() - interval '31 days' WHERE id = %s",
                 (cid,))
    conn.commit()
    assert claims.hold(conn, "cust3", "P") is not None; conn.commit()


def test_concurrent_holds_exactly_one_wins(conn):
    """Many simultaneous redemptions of one offer by one customer: exactly one succeeds."""
    attempts = 50
    barrier = threading.Barrier(attempts)
    results = []
    lock = threading.Lock()

    def worker():
        c = psycopg.connect(URL)
        try:
            barrier.wait()
            r = claims.hold(c, "cust-race", "P")
        except Exception as exc:  # recorded and asserted below
            r = exc
        finally:
            c.close()
        with lock:
            results.append(r)

    threads = [threading.Thread(target=worker) for _ in range(attempts)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    errors = [r for r in results if isinstance(r, Exception)]
    winners = [r for r in results if isinstance(r, uuid.UUID)]
    assert errors == []
    assert len(winners) == 1
    assert len(results) == attempts
