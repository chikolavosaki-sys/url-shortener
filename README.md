# URL Shortener

[![CI](https://github.com/chikolavosaki-sys/url-shortener/actions/workflows/test.yml/badge.svg)](https://github.com/chikolavosaki-sys/url-shortener/actions/workflows/test.yml)

Turns long links into short ones and counts their clicks. Built with FastAPI,
PostgreSQL and Redis, with a small web page and a JSON API.

## Features

- Random or custom short codes, with optional expiry
- Redis cache for redirects; the app keeps working if Redis goes down
- Click counts saved in batches, so popular links stay fast
- Rate limit on creating links, per IP address
- Versioned database migrations with Alembic
- Tests against real PostgreSQL and Redis, plus a Docker smoke test, in CI

## How it works

```mermaid
flowchart LR
    U[Visitor] -->|GET /code| A[FastAPI]
    A -->|1. look up code| R[(Redis)]
    A -->|2. only if not cached| P[(PostgreSQL)]
    A -->|3. redirect| U
    A -->|4. add 1 in memory| B[Click buffer]
    B -->|one batch per second| P
```

### Design decisions

| Problem | Solution | Trade-off |
|---|---|---|
| Two people request the same code at once | Insert first and let the database's unique index pick one winner | None |
| Each click updating the same row makes popular links slow | Count in memory, save once per second | A crash can lose about 1 second of clicks |
| A Redis outage makes every request wait | Circuit breaker: after one failure, skip Redis for 30 seconds | Slower redirects, and no rate limit, during an outage |
| A cached link could outlive its expiry | Cache time is never longer than the link's remaining life | None |

### Performance

Redirecting one popular link, 50 connections at once, median of three 5-second runs:

| Version | Redirects per second | Median wait |
|---|---|---|
| One database write per click (v1) | 163 | 266 ms |
| Batched clicks, no Redis | 198 | 190 ms |
| Batched clicks + Redis | 539 | 79 ms |

Measured on a 4-core laptop running everything (app, databases and load
generator), so compare the rows rather than reading them as production numbers.
Try it yourself with `python scripts/bench.py http://localhost:8000/<code>`.

## Run it

You need Docker.

```bash
git clone https://github.com/chikolavosaki-sys/url-shortener
cd url-shortener
docker compose up --build
```

Open <http://localhost:8000>, or <http://localhost:8000/docs> for the API.

### Develop and test

Needs Python 3.12 or newer.

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
docker compose up -d db redis

alembic upgrade head              # create or update the tables
uvicorn app.main:app --reload     # start the app
pytest                            # uses a separate url_shortener_test database
```

After changing a model, create a migration with
`alembic revision --autogenerate -m "what changed"`.

## API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/shorten` | Create a short link |
| `GET` | `/{code}` | Redirect (404 if unknown, 410 if expired) |
| `GET` | `/stats/{code}` | Click count and link details |
| `GET` | `/health` | Is the app running? |
| `GET` | `/health/ready` | Are the database and cache reachable? |

```bash
curl -X POST http://localhost:8000/shorten \
  -H "Content-Type: application/json" \
  -d '{"original_url": "https://github.com", "custom_code": "gh", "expires_in_days": 7}'
```

Only `original_url` is required. Stats are public to anyone who knows the code.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | required | PostgreSQL address |
| `REDIS_URL` | required | Redis address |
| `BASE_URL` | Render's URL, or `http://localhost:8000` | Start of every short link |
| `SHORT_CODE_LENGTH` | `6` | Length of random codes |
| `CACHE_TTL_SECONDS` | `3600` | How long a link stays cached |
| `RATE_LIMIT_PER_MINUTE` | `10` | New links per IP per minute (`0` = no limit) |
| `CLIENT_IP_HEADER` | none | Proxy header holding the visitor's real IP |

## Deploy (free)

The app and cache run on [Render](https://render.com), the database on
[Neon](https://neon.com). Render's own free database is deleted after 30 days.

1. On Neon, create a project in the Singapore region and copy its connection string.
2. On Render, choose **New → Blueprint** and pick this repository. Render reads
   [`render.yaml`](render.yaml).
3. Paste the connection string when asked for `DATABASE_URL`, then apply.

Tables are created on first start. Later pushes to `main` deploy once CI passes.
On the free plan the app sleeps after 15 idle minutes, and the next visit takes
about a minute to wake it.
