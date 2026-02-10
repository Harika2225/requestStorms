#!/usr/bin/env python3
"""
Load generator: high volume against /sync and /async, then print summary.
Usage:
  # Sync only, 200 requests
  python -m loadgen.run_loadgen --mode sync --count 200 --base http://localhost:8000

  # Async only (starts built-in callback receiver on 9999)
  python -m loadgen.run_loadgen --mode async --count 200 --base http://localhost:8000

  # Both modes
  python -m loadgen.run_loadgen --mode both --count 100 --base http://localhost:8000
"""
import argparse
import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path

# Add project root for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from loadgen.callback_receiver import get_and_clear_callbacks, create_app
from aiohttp import web


def percentile(sorted_values: list[float], p: float) -> float | None:
    if not sorted_values:
        return None
    k = (len(sorted_values) - 1) * (p / 100)
    f = int(k)
    c = f + 1 if f + 1 < len(sorted_values) else f
    return sorted_values[f] + (k - f) * (sorted_values[c] - sorted_values[f])


async def run_sync_load(
    base_url: str,
    count: int,
    payload: dict,
) -> tuple[int, int, list[float]]:
    success = 0
    failures = 0
    latencies: list[float] = []
    async with httpx.AsyncClient(timeout=60.0) as client:
        for i in range(count):
            start = time.perf_counter()
            try:
                r = await client.post(
                    f"{base_url}/sync",
                    json={"payload": {**payload, "index": i}},
                )
                if r.status_code == 200:
                    success += 1
                    latencies.append(time.perf_counter() - start)
                else:
                    failures += 1
            except Exception:
                failures += 1
    return success, failures, latencies


async def run_async_load(
    base_url: str,
    callback_base: str,
    count: int,
    payload: dict,
) -> tuple[int, int, dict[str, float]]:
    """Returns (success_acks, failures, request_id -> sent_at wall time)."""
    success = 0
    failures = 0
    sent_at: dict[str, float] = {}
    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(count):
            try:
                t0 = time.time()
                r = await client.post(
                    f"{base_url}/async",
                    json={
                        "payload": {**payload, "index": i},
                        "callback_url": f"{callback_base}/callback",
                    },
                )
                if r.status_code == 200:
                    data = r.json()
                    rid = data.get("request_id")
                    if rid:
                        sent_at[rid] = t0
                    success += 1
                else:
                    failures += 1
            except Exception:
                failures += 1
    return success, failures, sent_at


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


async def main() -> None:
    parser = argparse.ArgumentParser(description="Load generator for sync/async API")
    parser.add_argument("--base", default="http://localhost:8000", help="API base URL")
    parser.add_argument("--mode", choices=["sync", "async", "both"], default="both")
    parser.add_argument("--count", type=int, default=100, help="Requests per mode")
    parser.add_argument("--callback-port", type=int, default=9999)
    parser.add_argument("--wait-callbacks", type=float, default=60.0, help="Seconds to wait for async callbacks")
    args = parser.parse_args()

    callback_base = f"http://127.0.0.1:{args.callback_port}"
    payload = {"source": "loadgen", "ts": time.time()}

    # Start callback receiver for async
    if args.mode in ("async", "both"):
        app = create_app()
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", args.callback_port)
        await site.start()

    print(f"Base URL: {args.base}")
    print(f"Mode: {args.mode}, count: {args.count}")
    print("---")

    if args.mode in ("sync", "both"):
        n = args.count if args.mode == "sync" else args.count
        print("Running sync load...")
        success, failures, latencies = await run_sync_load(args.base, n, payload)
        total = success + failures
        print(f"\n[Sync] Total: {total}, Success: {success}, Failure: {failures}")
        if latencies:
            latencies.sort()
            print(f"  Latency (s) p50: {percentile(latencies, 50):.4f}")
            print(f"  Latency (s) p95: {percentile(latencies, 95):.4f}")
            print(f"  Latency (s) p99: {percentile(latencies, 99):.4f}")
        print()

    if args.mode in ("async", "both"):
        n = args.count if args.mode == "async" else args.count
        print("Running async load...")
        success, failures, sent_at = await run_async_load(
            args.base, callback_base, n, payload
        )
        total = success + failures
        print(f"\n[Async ACK] Total: {total}, Success: {success}, Failure: {failures}")

        # Wait for callbacks
        print(f"Waiting up to {args.wait_callbacks}s for callbacks...")
        await asyncio.sleep(args.wait_callbacks)

        callbacks = get_and_clear_callbacks()
        ttcb: list[float] = []
        for request_id, received_list in callbacks.items():
            if request_id not in sent_at or not received_list:
                continue
            sent_ts = sent_at[request_id]
            received_iso = received_list[0][0]
            try:
                recv_ts = parse_iso(received_iso).timestamp()
                ttcb.append(recv_ts - sent_ts)
            except Exception:
                continue
        print(f"  Callbacks received: {sum(len(v) for v in callbacks.values())} (unique requests: {len(callbacks)})")
        if ttcb:
            ttcb.sort()
            print(f"  Time-to-callback (s) p50: {percentile(ttcb, 50):.4f}")
            print(f"  Time-to-callback (s) p95: {percentile(ttcb, 95):.4f}")
            print(f"  Time-to-callback (s) p99: {percentile(ttcb, 99):.4f}")
        else:
            print("  Time-to-callback: no callbacks received in wait window")

    if args.mode in ("async", "both"):
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
