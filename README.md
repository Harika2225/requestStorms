# Sync API vs Async API (Callback) — Request Storms Demo

A Python backend that exposes the same "work" via **sync** and **async (callback)** styles, with a load generator to compare behaviour under high request volume.

## What’s in the repo

- **Backend** (`app/`): FastAPI app with shared work logic, SQLite persistence, and async callback delivery with retries.
- **Load generator** (`loadgen/`): CLI script that hammers both endpoints and prints a short summary (counts, sync latency percentiles, async time-to-callback).

## How to run locally

### 1. Install dependencies

```bash
cd /path/to/consumaAI
python -m venv .venv
source .venv/bin/activate   # or: .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

### 2. Start the API server

```bash
python run_server.py
```

Server listens on **http://localhost:8000**. Optional: set `DB_PATH` to change SQLite file (default `data/requests.db`).

### 3. Run the load generator

From the same machine (so the server can reach the built-in callback receiver):

```bash
# Sync and async, 100 requests each (default)
python -m loadgen.run_loadgen --base http://localhost:8000

# Sync only, 200 requests
python -m loadgen.run_loadgen --mode sync --count 200 --base http://localhost:8000

# Async only, 200 requests (starts callback receiver on port 9999)
python -m loadgen.run_loadgen --mode async --count 200 --base http://localhost:8000

# Both modes, 500 each, wait 90s for callbacks
python -m loadgen.run_loadgen --mode both --count 500 --base http://localhost:8000 --wait-callbacks 90
```

**Options:**

- `--base` — API base URL (default: `http://localhost:8000`)
- `--mode` — `sync` | `async` | `both` (default: `both`)
- `--count` — requests per mode (default: 100)
- `--callback-port` — port for the built-in callback receiver (default: 9999)
- `--wait-callbacks` — seconds to wait for async callbacks before printing stats (default: 60)

The script starts a small HTTP server on `127.0.0.1:9999` that accepts POSTs at `/callback` and records when each callback is received, so it can report **time-to-callback** (send time → callback received) p50/p95/p99.

## API surface

| Method | Path | Description |
|--------|------|-------------|
| POST   | `/sync`   | Body: `{"payload": {...}}`. Does work and returns result inline. |
| POST   | `/async`  | Body: `{"payload": {...}, "callback_url": "https://..."}`. Returns immediately with `request_id`; result is POSTed to `callback_url` later. |
| GET    | `/requests?mode=sync\|async` | List recent requests (optional `mode`, default `limit=100`). |
| GET    | `/requests/{id}` | Get one request (sync or async), including callback status. |
| GET    | `/healthz` | Health check. |

## Design decisions and tradeoffs

- **Shared work logic**  
  Both sync and async paths call the same `do_work(payload)` in `app/work.py`. Sync runs it in a thread via `run_in_executor`; async jobs are queued and workers also use `run_in_executor` so the event loop isn’t blocked by CPU.

- **“Work”**  
  Work is a small deterministic CPU burst (hashing + busy loop) so behaviour is reproducible and easy to demo. Duration is configurable in `app/work.py` (`WORK_DURATION_SEC`).

- **Persistence**  
  SQLite stores every request (id, mode, timestamps, callback_url, callback_attempts/status, result). Enough to query recent requests and trace an async request through to callback delivery or failure.

- **Callback handling**  
  - **Failures:** Timeout (10s) and up to 5 attempts with backoff (1, 2, 5, 10, 30s). Status is updated to `delivered` or `failed` and attempt count is persisted.  
  - **Ordering:** One in-process queue and a small worker pool (4 workers) process jobs FIFO; ordering is best-effort under concurrency.  
  - **Abuse prevention:** Callback URL is validated (http/https only, max length, optional localhost block). No arbitrary outbound SSRF to internal IPs in the default config.

- **Scaling under load**  
  Sync: each request holds a thread only for the duration of `do_work`. Async: accept path is quick (enqueue + ack); work and callback run in workers. Single process and single SQLite writer keep the demo simple; for higher throughput you’d add more workers, separate worker processes, or a proper queue (e.g. Redis).

- **Load generator**  
  Single-process CLI: runs sync and/or async in sequence, starts an in-process callback receiver for async, then prints total/success/failure, sync latency percentiles, and async time-to-callback percentiles. No separate service required.

## Callback payload

When the backend delivers the result, it POSTs to your `callback_url` with:

```json
{
  "request_id": "<uuid>",
  "result": { "checksum": "...", "input_size": ..., "work_seconds": ..., "status": "completed" },
  "status": "completed"
}
```

## Callback URL down?

If the callback URL is unreachable or returns errors, the backend retries up to 5 times with delays 1, 2, 5, 10, 30 seconds. After that, the request stays in the DB with `callback_status: "failed"` and `callback_attempts` set. You can trace it via `GET /requests/{id}`.

## Demo & Loom

For the 3–4 minute Loom: run the server, run the load generator (e.g. `--mode both --count 150`), show sync vs async behaviour and the summary stats. Show async callbacks (e.g. `GET /requests?mode=async` and `GET /requests/{id}` for one async request). Mention how you used AI tools (Cursor/Claude etc.) and what you contributed: design choices, debugging, architecture, testing.

## License

Internal/assignment use.
