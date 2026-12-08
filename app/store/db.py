"""Database connection and schema. The connection string comes from DATABASE_URL."""
import os

import psycopg

SCHEMA = """
CREATE TABLE IF NOT EXISTS rule_set_version (
    version     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    rules       JSONB NOT NULL,
    checksum    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publish_event (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version      INTEGER NOT NULL REFERENCES rule_set_version(version),
    published_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS active_version (
    id      INTEGER PRIMARY KEY CHECK (id = 1),
    version INTEGER NOT NULL REFERENCES rule_set_version(version)
);

CREATE TABLE IF NOT EXISTS quote (
    id           UUID PRIMARY KEY,
    version      INTEGER NOT NULL REFERENCES rule_set_version(version),
    cart         JSONB NOT NULL,
    total_minor  BIGINT NOT NULL,
    trace        JSONB NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS offer_claim (
    id           UUID PRIMARY KEY,
    customer_id  TEXT NOT NULL,
    offer_id     TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('HELD', 'CONFIRMED', 'RELEASED')),
    quote_id     UUID,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ
);

-- Backup guard: at most one live hold per customer and offer.
CREATE UNIQUE INDEX IF NOT EXISTS one_held_claim
    ON offer_claim (customer_id, offer_id) WHERE status = 'HELD';
"""


def connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(url)


def init_schema(conn):
    with conn.transaction():
        conn.execute(SCHEMA)
