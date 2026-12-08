"""Publish a new version during load, then replay 200 old quotes. All must match.

Needs the compose stack running:  REPLICA_URLS=http://localhost:8001,http://localhost:8002
It publishes its own rule sets, so do not run it while load.py is running.
"""
import json
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

URLS = [u for u in os.environ.get("REPLICA_URLS", "").split(",") if u]
pytestmark = pytest.mark.skipif(len(URLS) < 2, reason="set REPLICA_URLS to two replica URLs")

CASES = json.loads((pathlib.Path(__file__).parent / "golden" / "carts.json").read_text())
QUOTES = 200


def _publish(client, rules):
    r = client.post(f"{URLS[0]}/rule-sets", json={"rules": rules})
    assert r.status_code == 200, r.text
    version = r.json()["version"]
    client.post(f"{URLS[0]}/rule-sets/{version}/publish").raise_for_status()
    return version


def test_replay_matches_after_publish_during_load():
    # The first golden case has rules that change the total, so a wrong version shows up.
    case = CASES[0]
    body = {"lines": case["lines"], "visit_count": case.get("visit_count", 0)}
    with httpx.Client(timeout=30) as client:
        old = _publish(client, case["rules"])

        def quote(i):
            r = client.post(f"{URLS[i % 2]}/quotes", json=body)
            assert r.status_code == 200, r.text
            return r.json()

        with ThreadPoolExecutor(max_workers=20) as pool:
            futures = [pool.submit(quote, i) for i in range(QUOTES * 2)]
            for f in futures[:QUOTES]:
                f.result()
            new = _publish(client, [])  # lands while the rest are still in flight
            made = [f.result() for f in futures]

        made += [quote(0), quote(1)]  # guaranteed to be after the publish
        assert {q["version"] for q in made} == {old, new}

        before = [q for q in made if q["version"] == old][:QUOTES]
        assert len(before) == QUOTES

        def replay(i_q):
            i, q = i_q
            r = client.get(f"{URLS[i % 2]}/quotes/{q['quote_id']}/replay")
            assert r.status_code == 200, r.text
            out = r.json()
            expected = {k: v for k, v in q.items() if k != "quote_id"}
            assert out["match"] is True
            assert out["repriced"] == expected
            assert out["repriced"]["total_minor"] == case["expected_total"]

        with ThreadPoolExecutor(max_workers=20) as pool:
            list(pool.map(replay, enumerate(before)))
