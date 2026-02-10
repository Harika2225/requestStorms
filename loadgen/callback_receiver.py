"""
Minimal HTTP server that receives async callbacks and records (request_id, received_at).
Used by the load generator to measure time-to-callback.
"""
import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from aiohttp import web

# request_id -> list of (received_at_iso, body)
callbacks_received: dict[str, list[tuple[str, dict]]] = defaultdict(list)


async def handle_callback(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    request_id = body.get("request_id")
    if not request_id:
        return web.json_response({"error": "missing request_id"}, status=400)
    now = datetime.now(timezone.utc).isoformat()
    callbacks_received[request_id].append((now, body))
    return web.json_response({"status": "ok", "request_id": request_id})


def get_and_clear_callbacks() -> dict[str, list[tuple[str, dict]]]:
    global callbacks_received
    out = dict(callbacks_received)
    callbacks_received = defaultdict(list)
    return out


def create_app() -> web.Application:
    app = web.Application()
    app.router.add_post("/callback", handle_callback)
    return app


async def run_receiver(port: int = 9999) -> None:
    app = create_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Callback receiver listening on http://0.0.0.0:{port}/callback")
