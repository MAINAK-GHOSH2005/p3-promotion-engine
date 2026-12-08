"""p95 latency of POST /quotes: 30-line cart, 500 rules, fixed request rate.

    python harness/load.py
    python harness/load.py --rps 50 --seconds 10

Publishes its own rule set, which becomes the active version.
Requests are sent on a fixed schedule and latency is measured from the
scheduled time, so a server that falls behind shows it in the numbers.
Exit code 1 if any request fails or p95 is over the target.
"""
import argparse
import asyncio
import math
import os
import random
import sys
import time

import httpx

DEFAULT_URLS = "http://localhost:8001,http://localhost:8002"


def build_workload(n_rules=500, n_lines=30, n_skus=500, seed=1):
    """Same seed, same rules and cart. Rules are spread over the whole catalogue."""
    rng = random.Random(seed)
    cats = [f"cat{i}" for i in range(50)]
    catalogue = [(f"sku{i}", cats[i % len(cats)], rng.randrange(500, 5000)) for i in range(n_skus)]
    rules = []
    for i in range(n_rules):
        sku = catalogue[rng.randrange(n_skus)][0]
        rule = {"id": f"R{i:03d}", "priority": rng.randrange(1, 10)}
        kind = i % 4
        if kind == 0:
            rule.update(type="percent_off", scope={"sku": sku}, percent=rng.randrange(5, 40))
        elif kind == 1:
            rule.update(type="fixed_off", scope={"sku": sku}, amount=rng.randrange(50, 400))
        elif kind == 2:
            rule.update(type="buy_x_get_y",
                        buy={"scope": {"sku": sku}, "qty": 1},
                        get={"scope": {"category": rng.choice(cats)}, "qty": 1})
        else:
            other = catalogue[rng.randrange(n_skus)][0]
            rule.update(type="bundle", skus=[sku, other], price=800)
        rules.append(rule)
    lines = [{"sku": s, "category": c, "price": p} for s, c, p in rng.sample(catalogue, n_lines)]
    return rules, lines


def percentile(sorted_values, p):
    return sorted_values[max(0, math.ceil(p / 100 * len(sorted_values)) - 1)]


async def run(urls, rps, seconds, target_ms):
    rules, lines = build_workload()
    limits = httpx.Limits(max_connections=500, max_keepalive_connections=500)
    async with httpx.AsyncClient(timeout=30, limits=limits) as client:
        r = await client.post(f"{urls[0]}/rule-sets", json={"rules": rules})
        r.raise_for_status()
        version = r.json()["version"]
        (await client.post(f"{urls[0]}/rule-sets/{version}/publish")).raise_for_status()

        probe = await client.post(f"{urls[0]}/quotes", json={"lines": lines})
        probe.raise_for_status()
        out = probe.json()
        applicable = sum(1 for x in out["rejected"] if x["reason"] != "not_applicable")
        applicable += len(out["applied"])
        print(f"rules={len(rules)} lines={len(lines)} applicable={applicable} "
              f"search_truncated={out['search_truncated']}")

        latencies, errors = [], []
        start = time.perf_counter()

        async def one(i):
            due = start + i / rps
            await asyncio.sleep(max(0, due - time.perf_counter()))
            try:
                res = await client.post(f"{urls[i % len(urls)]}/quotes", json={"lines": lines})
                res.raise_for_status()
                latencies.append((time.perf_counter() - due) * 1000)
            except httpx.HTTPError as e:
                errors.append(type(e).__name__)

        total = int(rps * seconds)
        await asyncio.gather(*(one(i) for i in range(total)))
        elapsed = time.perf_counter() - start

    latencies.sort()
    print(f"sent={total} ok={len(latencies)} errors={len(errors)} "
          f"target_rps={rps} achieved_rps={len(latencies) / elapsed:.0f}")
    if errors:
        print("error types:", sorted(set(errors)))
    if not latencies:
        return 1
    p95 = percentile(latencies, 95)
    print(f"p50={percentile(latencies, 50):.1f}ms p95={p95:.1f}ms "
          f"p99={percentile(latencies, 99):.1f}ms")
    passed = not errors and p95 < target_ms
    print(f"p95 target {target_ms}ms: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--urls", default=os.environ.get("REPLICA_URLS") or DEFAULT_URLS)
    ap.add_argument("--rps", type=int, default=200)
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--target-ms", type=float, default=50)
    a = ap.parse_args()
    sys.exit(asyncio.run(run(a.urls.split(","), a.rps, a.seconds, a.target_ms)))
