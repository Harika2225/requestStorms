"""
Shared deterministic work logic used by both sync and async endpoints.
Simulates CPU-bound work without blocking the async event loop.
"""
import hashlib
import time
from typing import Any


# Simulated work duration in seconds (tunable for demo)
WORK_DURATION_SEC = 0.1


def do_work(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Deterministic work: hash the payload and optionally simulate CPU time.
    Returns a result dict with checksum and metadata.
    """
    import json
    raw = json.dumps(payload, sort_keys=True)
    checksum = hashlib.sha256(raw.encode()).hexdigest()
    start = time.perf_counter()
    # Simulate CPU work (in real code this would be offloaded to thread pool)
    deadline = start + WORK_DURATION_SEC
    while time.perf_counter() < deadline:
        hashlib.sha256(raw.encode()).hexdigest()  # burn CPU
    elapsed = time.perf_counter() - start
    return {
        "checksum": checksum,
        "input_size": len(raw),
        "work_seconds": round(elapsed, 4),
        "status": "completed",
    }
