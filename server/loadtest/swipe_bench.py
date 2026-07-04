"""Swipe-endpoint load test.

Signs up a pool of throwaway users, then fires concurrent POST /api/swipes
requests (each user swiping other pool members) and reports latency
percentiles and match count. Load generation can be spread over multiple
processes (--procs) since a single Python event loop saturates well before
the server does.

    .venv/bin/python loadtest/swipe_bench.py \
        --users 100 --swipes 5000 --concurrency 50 --procs 2

Run against a server started with several workers for representative numbers:
    .venv/bin/python -m uvicorn app.main:app --workers 4 --port 8000
"""

import argparse
import asyncio
import multiprocessing as mp
import random
import statistics
import time


async def _signup_pool(base: str, users: int) -> list[tuple[int, str]]:
    import httpx

    run_id = int(time.time())
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:

        async def signup(i: int) -> tuple[int, str]:
            r = await client.post(
                "/api/auth/signup",
                json={
                    "email": f"bench-{run_id}-{i}@bench-load.example.com",
                    "password": "password123",
                    "name": f"Bench{i}",
                    "birthdate": "1995-01-01",
                    "gender": "nonbinary",
                    "pref_gender": "everyone",
                    "lat": 37.7749 + (i % 50) * 1e-4,
                    "lng": -122.4194 + (i // 50) * 1e-4,
                },
            )
            r.raise_for_status()
            data = r.json()
            return data["user"]["id"], data["token"]

        return list(await asyncio.gather(*(signup(i) for i in range(users))))


def _build_plan(
    pool: list[tuple[int, str]], swipes: int
) -> list[tuple[str, int, bool]]:
    """Unique (swiper, target) pairs so the hot path — not the dedup
    short-circuit — is what gets measured; shuffled to interleave users
    like real traffic."""
    rng = random.Random(7)
    ids = [uid for uid, _ in pool]
    plan: list[tuple[str, int, bool]] = []
    per_user = swipes // len(pool) + 1
    for uid, token in pool:
        targets = [t for t in ids if t != uid]
        rng.shuffle(targets)
        plan.extend((token, t, rng.random() < 0.5) for t in targets[:per_user])
    plan = plan[:swipes]
    rng.shuffle(plan)
    return plan


def _worker(base, plan, concurrency, out: mp.Queue) -> None:
    import httpx

    async def run():
        latencies: list[float] = []
        matches = 0
        statuses: dict = {}
        sem = asyncio.Semaphore(concurrency)
        async with httpx.AsyncClient(base_url=base, timeout=30) as client:

            async def fire(token, target, liked):
                nonlocal matches
                async with sem:
                    t0 = time.perf_counter()
                    try:
                        r = await client.post(
                            "/api/swipes",
                            json={"target_id": target, "liked": liked},
                            headers={"Authorization": f"Bearer {token}"},
                        )
                        statuses[r.status_code] = statuses.get(r.status_code, 0) + 1
                        if r.status_code == 200:
                            latencies.append((time.perf_counter() - t0) * 1000)
                            if r.json().get("matched"):
                                matches += 1
                    except Exception as e:
                        key = type(e).__name__
                        statuses[key] = statuses.get(key, 0) + 1

            await asyncio.gather(*(fire(*p) for p in plan))
        return latencies, matches, statuses

    out.put(asyncio.run(run()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--users", type=int, default=100)
    ap.add_argument("--swipes", type=int, default=5000)
    ap.add_argument("--concurrency", type=int, default=50,
                    help="total in-flight requests, split across --procs")
    ap.add_argument("--procs", type=int, default=2)
    args = ap.parse_args()

    print(f"signing up {args.users} bench users…")
    pool = asyncio.run(_signup_pool(args.base, args.users))
    plan = _build_plan(pool, args.swipes)

    chunk = len(plan) // args.procs + 1
    per_proc_conc = max(1, args.concurrency // args.procs)
    out: mp.Queue = mp.Queue()
    procs = [
        mp.Process(
            target=_worker,
            args=(args.base, plan[i * chunk : (i + 1) * chunk], per_proc_conc, out),
        )
        for i in range(args.procs)
    ]

    print(
        f"firing {len(plan)} swipes: {args.procs} procs × "
        f"{per_proc_conc} in-flight…"
    )
    t0 = time.perf_counter()
    for p in procs:
        p.start()
    results = [out.get() for _ in procs]
    for p in procs:
        p.join()
    wall = time.perf_counter() - t0

    latencies = sorted(l for r in results for l in r[0])
    matches = sum(r[1] for r in results)
    statuses: dict = {}
    for r in results:
        for k, v in r[2].items():
            statuses[k] = statuses.get(k, 0) + v

    if not latencies:
        raise SystemExit(f"no successful swipes; statuses={statuses}")

    def pct(p: float) -> float:
        return latencies[min(int(len(latencies) * p), len(latencies) - 1)]

    print("\n== results ==")
    print(f"statuses   : {statuses}")
    print(f"throughput : {len(latencies) / wall:,.0f} swipes/s (wall {wall:.1f}s)")
    print(f"latency ms : p50={pct(0.50):.1f} p90={pct(0.90):.1f} "
          f"p99={pct(0.99):.1f} max={latencies[-1]:.1f} "
          f"mean={statistics.fmean(latencies):.1f}")
    print(f"matches    : {matches}")


if __name__ == "__main__":
    main()
