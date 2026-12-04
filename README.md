# Wallet Service

A Django REST Framework wallet service with JWT authentication, a server rendered dashboard, asynchronous Celery transaction processing, a double entry style ledger, user scoped audit and event logs, and JSON statements. SQLite is used locally with WAL mode and a 30 second busy timeout; database settings are isolated so PostgreSQL can replace it later.

## Design

- **Ownership:** the acting user comes from authenticated `request.user`. Balance, operations, logs, and statements are always queried with that owner. Operation and statement IDs are only lookup keys inside an owner-filtered query.
- **Money and ledger:** all values use `DecimalField`; each successful transfer records equal and opposite ledger entries in one database transaction. Failure rolls both wallet updates back. Transfers must leave the sender with a strictly positive balance.
- **Idempotency:** every deposit/transfer requires an idempotency key unique per owner. Repeating a key with the same payload returns the original operation; changing the payload under that key is rejected.
- **Async work:** HTTP requests persist PENDING records and enqueue work after commit. Workers persist PROCESSING/SUCCEEDED/FAILED and event logs. Transaction business validation runs in the worker and failures remain visible.
- **SQLite:** WAL, NORMAL synchronous mode, busy timeout, and immediate transactions reduce lock contention and protect read-modify-write operations. SQLite remains a single-writer database; deploy with one Celery worker process (`--concurrency=1`) for this local stack. PostgreSQL is recommended for higher write throughput.
- **Audit:** user creation/update snapshots and changed fields are written to a dedicated audit table. User initiated activity is separately stored in event logs.
- **API sessions:** every protected API call validates the access token and its server-side session. Access and refresh tokens both expire after five minutes. Refreshing rotates and revokes the previous refresh token; if refresh expires, the user must sign in again. `POST /api/auth/logout/` revokes the current session immediately.
- **Rate limits:** anonymous requests are limited to 30/minute and authenticated requests to 120/minute. Login is limited to 5/minute, refresh and logout to 10/minute, registration to 5/hour, and write operations to 30/minute. Throttle counters are stored in Redis database 1.

## Run locally

Requires Python 3.12 and Redis. Create a virtual environment, install the pinned packages, then:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

In another terminal, run Redis and start a worker:

```bash
celery -A config worker --loglevel=info --concurrency=1
```

Set `CELERY_BROKER_URL` if Redis is not at `redis://localhost:6379/0`. The default SQLite file is `db.sqlite3` in the project directory; set `SQLITE_PATH` to change it.

## Docker Compose

Copy `.env.example` to `.env` and replace `SECRET_KEY` before starting the stack. Compose reads `.env` automatically; its container networking settings override the local Redis and SQLite URLs from the example.

```bash
docker-compose up -d
```

The dashboard/API listens on `http://localhost:8000/`. The named `wallet_data` and `redis_data` volumes preserve database and broker state through container restarts and `docker-compose down && docker-compose up -d`. `docker-compose down -v` removes those volumes. For real deployment, set a strong `SECRET_KEY` environment variable.

## Tests

Run the test suite with:

```bash
python manage.py test wallet
```

The suite covers completed and refused transfers, balance conservation, ledger/log persistence, duplicate idempotency keys, changed-payload rejection, and concurrent transfers.

## API

Interactive Swagger documentation is available at `http://localhost:8000/api/docs/`. The OpenAPI schema is available at `http://localhost:8000/api/schema/`.

### Authentication

Create an account:

```bash
curl -X POST http://localhost:8000/api/auth/register/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"alice","email":"alice@example.com","password":"a-strong-password"}'
```

Obtain JWT access and refresh tokens:

```bash
curl -X POST http://localhost:8000/api/auth/token/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"alice","password":"a-strong-password"}'
```

Send `Authorization: Bearer <access-token>` on authenticated requests. Access and refresh tokens expire after five minutes. Call `/api/auth/token/refresh/` before the refresh token expires; a successful refresh returns a new access token and a rotated refresh token. If refresh expires or the endpoint returns `401`, discard both tokens and sign in again. Log out the current device/session with `POST /api/auth/logout/` and its access token.

Applying this change invalidates JWTs issued before server-side session IDs were introduced. Sign in again to receive a session-bound token pair.

### Routes

- `GET /api/balance/` — caller's balance.
- `POST /api/deposits/` — JSON `{"amount":"25.00","idempotency_key":"deposit-001"}`. Responds `202` with operation ID.
- `POST /api/transfers/` — JSON `{"amount":"10.00","idempotency_key":"transfer-001","recipient_username":"bob"}`. Responds `202`.
- `POST /api/auth/logout/` — requires the current access token and revokes its session immediately.
- `GET /api/operations/` and `GET /api/operations/<uuid>/` — caller's transaction states and logs.
- `GET /api/logs/` — caller's recent event logs.
- `POST /api/statements/` — optional JSON filters `{"start":"2026-01-01","end":"2026-01-31","type":"DEPOSIT"}`. Responds `202` with statement ID.
- `GET /api/statements/<uuid>/` — status and, when ready, the JSON payload.

The browser dashboard at `/` requires a session login and provides registration, deposit, transfer, balance, operation status, and logs.
