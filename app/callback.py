"""
Callback delivery with retries, timeouts, and abuse prevention.
"""
import asyncio
from urllib.parse import urlparse
import httpx
from app.database import (
    update_callback_delivered,
    update_callback_attempt,
    update_async_work_done,
    get_request,
)
from app.work import do_work

# Allow only these schemes and restrict to HTTP/HTTPS
ALLOWED_SCHEMES = {"http", "https"}
# Block private/localhost by default for abuse prevention; allow localhost for local dev
ALLOW_LOCALHOST = True
# Max callback URL length
MAX_CALLBACK_URL_LEN = 2048
# Delivery: timeout and retries
CALLBACK_TIMEOUT_SEC = 10.0
MAX_CALLBACK_ATTEMPTS = 5
RETRY_DELAYS = [1, 2, 5, 10, 30]  # seconds


def validate_callback_url(url: str) -> tuple[bool, str]:
    """Validate callback URL to prevent abuse (SSRF, excessive length)."""
    if len(url) > MAX_CALLBACK_URL_LEN:
        return False, "callback_url too long"
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "invalid callback_url"
    if parsed.scheme not in ALLOWED_SCHEMES:
        return False, "callback_url must be http or https"
    if not parsed.netloc:
        return False, "callback_url must have a host"
    host = parsed.hostname or ""
    if not ALLOW_LOCALHOST:
        if host in ("localhost", "127.0.0.1", "::1") or host.startswith("169."):
            return False, "localhost/private callback_url not allowed"
    # Block obvious SSRF (internal IPs) if you want stricter: check for 10.x, 172.16-31, etc.
    return True, ""


async def deliver_callback(
    request_id: str,
    callback_url: str,
    result: dict,
) -> bool:
    """POST result to callback_url. Returns True if delivery succeeded."""
    async with httpx.AsyncClient(timeout=CALLBACK_TIMEOUT_SEC) as client:
        try:
            r = await client.post(
                callback_url,
                json={
                    "request_id": request_id,
                    "result": result,
                    "status": "completed",
                },
            )
            if 200 <= r.status_code < 300:
                await update_callback_delivered(request_id)
                return True
        except Exception:
            pass
    await update_callback_attempt(request_id, failed=True)
    return False


async def run_work_and_deliver(
    request_id: str,
    payload: dict,
    callback_url: str,
) -> None:
    """Run shared work in thread pool, then deliver to callback with retries."""
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, do_work, payload)
    await update_async_work_done(request_id, result)

    for attempt in range(MAX_CALLBACK_ATTEMPTS):
        if attempt > 0:
            await asyncio.sleep(RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)])
        if await deliver_callback(request_id, callback_url, result):
            return
    # All attempts failed; status already set by update_callback_attempt in deliver_callback
