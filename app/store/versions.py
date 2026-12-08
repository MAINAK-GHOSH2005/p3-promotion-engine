"""Rule-set versions: immutable rows, plus one pointer that says which version is active."""
import hashlib
import json

from psycopg.types.json import Jsonb

from app.engine.rules import validate_rule


def _checksum(rules):
    canonical = json.dumps(rules, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def create_version(conn, rules):
    """Store a new immutable version. It is not active until publish_version is called."""
    ids = [r.get("id") for r in rules]
    if len(set(ids)) != len(ids):
        raise ValueError("rule IDs must be unique within a version")
    for r in rules:
        validate_rule(r)
    with conn.transaction():
        row = conn.execute(
            "INSERT INTO rule_set_version (rules, checksum) VALUES (%s, %s) RETURNING version",
            (Jsonb(rules), _checksum(rules)),
        ).fetchone()
    return row[0]


def publish_version(conn, version):
    """Move the active pointer to this version. The pointer and the publish log change together."""
    with conn.transaction():
        exists = conn.execute(
            "SELECT 1 FROM rule_set_version WHERE version = %s", (version,)
        ).fetchone()
        if exists is None:
            raise KeyError(f"no rule-set version {version}")
        conn.execute("INSERT INTO publish_event (version) VALUES (%s)", (version,))
        conn.execute(
            """INSERT INTO active_version (id, version) VALUES (1, %s)
               ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version""",
            (version,),
        )


def active_version(conn):
    row = conn.execute("SELECT version FROM active_version WHERE id = 1").fetchone()
    return row[0] if row else None


def load_rules(conn, version):
    row = conn.execute(
        "SELECT rules FROM rule_set_version WHERE version = %s", (version,)
    ).fetchone()
    if row is None:
        raise KeyError(f"no rule-set version {version}")
    return row[0]
