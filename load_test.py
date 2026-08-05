"""
Fires N concurrent generation requests over WebSocket and reports latency
percentiles once they all complete. Run this against your own running
server to get real numbers, not made-up ones, for your resume.

Usage:
    python load_test.py --n 20 --url ws://localhost:8000/ws/generate
"""

import argparse
import asyncio
import json
import statistics
import time

import websockets


async def one_request(url: str, prompt: str) -> dict:
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"prompt": prompt}))
        final = None
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("status") in ("done", "failed", "rejected"):
                final = msg
                break
        return final


async def main(n: int, url: str):
    prompts = [f"a lighthouse at sunset, request #{i}" for i in range(n)]
    start = time.monotonic()
    results = await asyncio.gather(*(one_request(url, p) for p in prompts))
    wall_clock_s = time.monotonic() - start

    done = [r for r in results if r["status"] == "done"]
    rejected = [r for r in results if r["status"] == "rejected"]
    failed = [r for r in results if r["status"] == "failed"]

    print(f"\n{n} requests fired concurrently")
    print(f"wall clock time: {wall_clock_s:.2f}s")
    print(f"done: {len(done)}  rejected: {len(rejected)}  failed: {len(failed)}\n")

    if done:
        totals = [r["total_ms"] for r in done]
        waits = [r["queue_wait_ms"] for r in done]
        gens = [r["generation_ms"] for r in done]

        def pct(data, p):
            data = sorted(data)
            k = int(len(data) * p)
            return data[min(k, len(data) - 1)]

        print("total_ms   :", f"p50={pct(totals,0.5):.0f}  p95={pct(totals,0.95):.0f}  max={max(totals):.0f}")
        print("queue_wait :", f"p50={pct(waits,0.5):.0f}  p95={pct(waits,0.95):.0f}  max={max(waits):.0f}")
        print("gen_ms     :", f"p50={pct(gens,0.5):.0f}  p95={pct(gens,0.95):.0f}  max={max(gens):.0f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--url", type=str, default="ws://localhost:8000/ws/generate")
    args = parser.parse_args()
    asyncio.run(main(args.n, args.url))
