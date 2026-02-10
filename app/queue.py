"""
In-process queue for async jobs: one producer (POST /async) and N workers.
Maintains ordering per request; workers process one job at a time for simplicity.
"""
import asyncio
from typing import Any
from app.callback import run_work_and_deliver

async_job_queue: asyncio.Queue[tuple[str, dict[str, Any], str]] | None = None


async def get_queue() -> asyncio.Queue:
    global async_job_queue
    if async_job_queue is None:
        async_job_queue = asyncio.Queue()
    return async_job_queue


async def enqueue_async_job(request_id: str, payload: dict[str, Any], callback_url: str) -> None:
    q = await get_queue()
    await q.put((request_id, payload, callback_url))


WORKER_COUNT = 4


async def worker(worker_id: int) -> None:
    """Process jobs from queue (FIFO across workers)."""
    q = await get_queue()
    while True:
        try:
            request_id, payload, callback_url = await q.get()
            try:
                await run_work_and_deliver(request_id, payload, callback_url)
            except Exception:
                pass
            finally:
                q.task_done()
        except asyncio.CancelledError:
            break


async def start_workers() -> list[asyncio.Task]:
    return [asyncio.create_task(worker(i)) for i in range(WORKER_COUNT)]
