"""
FastAPI app: sync/async endpoints, request listing, health.
"""
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from app.database import init_db, insert_request, update_sync_completed, list_requests, get_request
from app.models import (
    SyncInput,
    SyncResponse,
    AsyncInput,
    AsyncAckResponse,
    RequestMode,
)
from app.work import do_work
from app.callback import validate_callback_url
from app.queue import enqueue_async_job, start_workers


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    workers = await start_workers()
    yield
    for t in workers:
        t.cancel()
    await asyncio.gather(*workers, return_exceptions=True)


import asyncio

app = FastAPI(title="Sync vs Async API", lifespan=lifespan)


@app.get("/")
async def root():
    """Root: point users to real endpoints and docs."""
    return {
        "service": "Sync vs Async API",
        "docs": "/docs",
        "health": "/healthz",
        "endpoints": {
            "POST /sync": "payload → result inline",
            "POST /async": "payload + callback_url → ack, then callback with result",
            "GET /requests": "?mode=sync|async — list recent requests",
            "GET /requests/{id}": "get one request (trace async → callback)",
        },
    }


@app.post("/sync", response_model=SyncResponse)
async def sync_endpoint(body: SyncInput) -> SyncResponse:
    request_id = str(uuid.uuid4())
    await insert_request(request_id, RequestMode.SYNC.value)
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, do_work, body.payload)
    await update_sync_completed(request_id, result)
    return SyncResponse(request_id=request_id, result=result)


@app.post("/async", response_model=AsyncAckResponse)
async def async_endpoint(body: AsyncInput) -> AsyncAckResponse:
    ok, err = validate_callback_url(str(body.callback_url))
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    request_id = str(uuid.uuid4())
    await insert_request(request_id, RequestMode.ASYNC.value, callback_url=str(body.callback_url))
    await enqueue_async_job(request_id, body.payload, str(body.callback_url))
    return AsyncAckResponse(request_id=request_id)


@app.get("/requests")
async def requests_list(
    mode: str | None = Query(None, description="sync | async"),
    limit: int = Query(100, ge=1, le=1000),
) -> list:
    if mode and mode not in ("sync", "async"):
        raise HTTPException(status_code=400, detail="mode must be sync or async")
    return await list_requests(mode=mode, limit=limit)


@app.get("/requests/{request_id}")
async def request_detail(request_id: str) -> dict:
    record = await get_request(request_id)
    if not record:
        raise HTTPException(status_code=404, detail="request not found")
    return record


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}
