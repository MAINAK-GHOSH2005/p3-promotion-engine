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


class HoldIn(BaseModel):
    customer_id: str
    offer_id: str
    quote_id: uuid.UUID | None = None


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/versions")
def create_version(body: RulesIn):
    with connect() as conn:
        try:
            return {"version": versions.create_version(conn, body.rules)}
        except ValueError as e:
            raise HTTPException(422, str(e))


@app.post("/versions/{version}/publish")
def publish(version: int):
    with connect() as conn:
        try:
            versions.publish_version(conn, version)
        except KeyError as e:
            raise HTTPException(404, str(e))
    return {"active": version}


@app.get("/versions/active")
def active():
    with connect() as conn:
        return {"version": versions.active_version(conn)}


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


@app.post("/claims/hold")
def hold(body: HoldIn):
    with connect() as conn:
        cid = claims.hold(conn, body.customer_id, body.offer_id, body.quote_id)
    if cid is None:
        raise HTTPException(409, "offer already claimed")
    return {"claim_id": str(cid)}


@app.post("/claims/{claim_id}/confirm")
def confirm(claim_id: uuid.UUID):
    with connect() as conn:
        if not claims.confirm(conn, claim_id):
            raise HTTPException(409, "hold expired or not found")
    return {"status": "CONFIRMED"}


@app.post("/claims/{claim_id}/release")
def release(claim_id: uuid.UUID):
    with connect() as conn:
        if not claims.release(conn, claim_id):
            raise HTTPException(409, "not a live hold")
    return {"status": "RELEASED"}
