"""200 requests fight for one offer across two replicas; exactly one may win.

Needs the compose stack running:  REPLICA_URLS=http://localhost:8001,http://localhost:8002
"""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

URLS = [u for u in os.environ.get("REPLICA_URLS", "").split(",") if u]
pytestmark = pytest.mark.skipif(len(URLS) < 2, reason="set REPLICA_URLS to two replica URLs")


def test_exactly_one_winner_across_replicas():
    customer, offer = f"cust-{uuid.uuid4()}", "WELCOME10"
    with httpx.Client(timeout=30, limits=httpx.Limits(max_connections=200)) as client:
        v = client.post(f"{URLS[0]}/rule-sets", json={"rules": []})
        assert v.status_code == 200, v.text
        client.post(f"{URLS[0]}/rule-sets/{v.json()['version']}/publish").raise_for_status()
        q = client.post(f"{URLS[0]}/quotes", json={"lines": []})
        assert q.status_code == 200, q.text
        quote_id = q.json()["quote_id"]

        def attempt(i):
            r = client.post(
                f"{URLS[i % 2]}/quotes/{quote_id}/redeem",
                json={"customer_id": customer, "offer_id": offer},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=200) as pool:
            codes = list(pool.map(attempt, range(200)))
    assert codes.count(200) == 1
    assert codes.count(409) == 199
