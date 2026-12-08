"""HTTP API. Every request opens its own connection; all state lives in Postgres."""
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.store import claims, quotes, versions
from app.store.db import SCHEMA, connect

app = FastAPI(title="p3-promotion-engine")


@app.on_event("startup")
def _init():
    # Two replicas start together, so serialise schema creation with an advisory lock.
    with connect() as conn:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(727)")
            conn.execute(SCHEMA)


class RulesIn(BaseModel):
    rules: list[dict]


class QuoteIn(BaseModel):
    lines: list[dict]
    customer_id: str | None = None
    visit_count: int = 0


class RedeemIn(BaseModel):
    customer_id: str
    offer_id: str


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/rule-sets")
def create_rule_set(body: RulesIn):
    with connect() as conn:
        try:
            return {"version": versions.create_version(conn, body.rules)}
        except ValueError as e:
            raise HTTPException(422, str(e))


@app.post("/rule-sets/{version}/publish")
def publish(version: int):
    with connect() as conn:
        try:
            versions.publish_version(conn, version)
        except KeyError as e:
            raise HTTPException(404, str(e))
    return {"active": version}


@app.post("/quotes")
def create_quote(body: QuoteIn):
    with connect() as conn:
        try:
            qid, result = quotes.create_quote(
                conn, body.lines, body.customer_id, body.visit_count
            )
        except RuntimeError as e:
            raise HTTPException(409, str(e))
    return {"quote_id": str(qid), **result}


@app.get("/quotes/{quote_id}/replay")
def replay(quote_id: uuid.UUID):
    with connect() as conn:
        out = quotes.replay(conn, quote_id)
    if out is None:
        raise HTTPException(404, "unknown quote")
    return out


@app.post("/quotes/{quote_id}/redeem")
def redeem(quote_id: uuid.UUID, body: RedeemIn):
    with connect() as conn:
        if conn.execute("SELECT 1 FROM quote WHERE id = %s", (quote_id,)).fetchone() is None:
            raise HTTPException(404, "unknown quote")
        order_id = claims.hold(conn, body.customer_id, body.offer_id, quote_id)
    if order_id is None:
        raise HTTPException(409, "customer_limit_reached")
    return {"order_id": str(order_id)}


@app.post("/orders/{order_id}/confirm")
def confirm(order_id: uuid.UUID):
    with connect() as conn:
        if not claims.confirm(conn, order_id):
            raise HTTPException(409, "hold expired or not found")
    return {"status": "CONFIRMED"}


@app.post("/orders/{order_id}/abandon")
def abandon(order_id: uuid.UUID):
    with connect() as conn:
        if not claims.release(conn, order_id):
            raise HTTPException(409, "not a live hold")
    return {"status": "RELEASED"}
