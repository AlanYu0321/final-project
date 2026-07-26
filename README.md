# Store Locator API

FastAPI backend for searching retail store locations and managing store and user data. The app includes public location search, JWT authentication, role-based admin routes, CSV imports, PostgreSQL persistence, optional Redis caching/rate limiting, optional Kafka event publishing through a transactional outbox, and optional MongoDB-backed search/activity logs.

## Features

- Public store search by coordinates, street address, or ZIP code
- Radius search with distance sorting
- Filters for services, store type, and open-now status
- Address and ZIP-code geocoding with cache support
- JWT access and refresh tokens
- Role-based access for `admin`, `marketer`, and `viewer`
- Admin store CRUD and CSV import APIs
- Admin user management APIs
- PostgreSQL-backed application data
- Optional Redis cache and rate limiter backend
- Optional Kafka publishing for auth, store, and user lifecycle events
- Optional MongoDB search logs and admin activity/audit logs
- Admin endpoints for reading MongoDB search and audit logs
- Celery task for publishing queued outbox events
- SQLite-backed pytest fixtures for local tests

## Project Structure

```text
app/
  main.py              FastAPI app entry point and health checks
  api/                 Auth, public store, admin store, admin user, and activity routes
  core/                Configuration, security, permissions, and rate limiting
  db/                  SQLAlchemy session, metadata, SQL schema, and seed script
  models/              SQLAlchemy ORM models
  schemas/             Pydantic request and response schemas
  services/            Search, geocoding, cache, CSV import, Kafka, MongoDB, and outbox logic
  utils/               Distance, hours, and validation helpers
  workers/             Celery app and outbox publishing task
  tests/               Pytest test suite
```

Sample store datasets are included as `stores_50.csv` and `stores_1000.csv`.

## System Design

Open `system-design.html` in a browser for the architecture view, request flows, MongoDB document examples, and operational failure-handling notes.

## Requirements

- Python 3.12 recommended
- PostgreSQL for running the application locally
- Redis optional unless `CACHE_BACKEND=redis` or Celery is used
- Kafka optional unless `KAFKA_ENABLED=true`
- MongoDB optional unless `MONGO_ENABLED=true`
- Python dependencies from `requirements.txt`

## Configuration

The app reads environment variables directly and also loads a local `.env` file when present. At minimum, local development needs `DATABASE_URL` and `JWT_SECRET_KEY`.

```env
APP_NAME=store-locator
APP_VERSION=1.0.0
APP_ENV=development
APP_HOST=127.0.0.1
APP_PORT=8000

DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres
DB_SCHEMA=store_locator

JWT_SECRET_KEY=change-me
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_DAYS=7
REFRESH_TOKEN_EXPIRE_DAYS=7

CACHE_BACKEND=memory
REDIS_URL=redis://localhost:6379/0

KAFKA_ENABLED=false
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
KAFKA_CLIENT_ID=store-locator-api
KAFKA_STORE_EVENTS_TOPIC=store-events
KAFKA_USER_EVENTS_TOPIC=user-events
KAFKA_AUTH_EVENTS_TOPIC=auth-events

MONGO_ENABLED=false
MONGO_URL=mongodb://localhost:27017
MONGO_DATABASE=store_locator
MONGO_SEARCH_LOGS_COLLECTION=search_logs
MONGO_ACTIVITY_LOGS_COLLECTION=activity_logs

CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2
OUTBOX_PUBLISH_BATCH_SIZE=50
OUTBOX_RETRY_BASE_SECONDS=30
OUTBOX_RETRY_MAX_SECONDS=1800

GEOCODER_PROVIDER=nominatim
GEOCODER_USER_AGENT=store-locator-app
SEARCH_RESULTS_LIMIT=100
```

## Local Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a `.env` file using the configuration keys above, then create the configured PostgreSQL database/schema. The SQL schema file is at:

```text
app/db/schema.sql
```

Seed the default users and create any missing SQLAlchemy tables:

```bash
python -m app.db.insert_data
```

Default seeded accounts:

| Email | Password | Role |
| --- | --- | --- |
| `admin@test.com` | `Password123!` | `admin` |
| `marketer@test.com` | `Password123!` | `marketer` |
| `viewer@test.com` | `Password123!` | `viewer` |

Start the API:

```bash
uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000`. Interactive docs are available at `http://127.0.0.1:8000/docs`.

## Docker Compose

Docker Compose starts the API, PostgreSQL, Redis, Kafka, MongoDB, and a Celery worker:

```bash
docker compose up --build
```

The compose configuration uses:

- API: `http://127.0.0.1:8000`
- PostgreSQL: `localhost:5432`
- Redis: `localhost:6379`
- Kafka: `localhost:9092`
- MongoDB: `localhost:27017`

Seed the default users after the services are running:

```bash
docker compose exec api python -m app.db.insert_data
```

## API Routes

| Method | Path | Description | Auth |
| --- | --- | --- | --- |
| `GET` | `/` | Root greeting | No |
| `GET` | `/health` | App, database, cache, Kafka, and MongoDB health | No |
| `POST` | `/api/auth/login` | Login and receive access/refresh tokens | No |
| `POST` | `/api/auth/refresh` | Refresh an access token | No |
| `POST` | `/api/auth/logout` | Revoke a refresh token | No |
| `POST` | `/api/stores/search` | Search stores | No |
| `POST` | `/api/admin/stores/` | Create a store | Admin, marketer |
| `GET` | `/api/admin/stores/` | List stores | Admin, marketer, viewer |
| `GET` | `/api/admin/stores/{store_id}` | Get one store | Admin, marketer, viewer |
| `PATCH` | `/api/admin/stores/{store_id}` | Update a store | Admin, marketer |
| `DELETE` | `/api/admin/stores/{store_id}` | Deactivate a store | Admin, marketer |
| `POST` | `/api/admin/stores/import` | Import stores from CSV | Admin, marketer |
| `POST` | `/api/admin/users/` | Create a user | Admin |
| `GET` | `/api/admin/users/` | List users | Admin |
| `PUT` | `/api/admin/users/{user_id}` | Update a user | Admin |
| `DELETE` | `/api/admin/users/{user_id}` | Deactivate a user | Admin |
| `GET` | `/api/admin/activity/search-logs` | List MongoDB search logs | Admin |
| `GET` | `/api/admin/activity/audit-logs` | List MongoDB audit/activity logs | Admin |

## Usage Examples

### Login

```bash
curl -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@test.com","password":"Password123!"}'
```

Use the returned access token for protected routes:

```text
Authorization: Bearer <access_token>
```

### Search Stores by Coordinates

```bash
curl -X POST http://127.0.0.1:8000/api/stores/search \
  -H "Content-Type: application/json" \
  -d '{
    "latitude": 41.8781,
    "longitude": -87.6298,
    "radius_miles": 10,
    "services": ["pickup"],
    "store_types": ["regular"],
    "open_now": false
  }'
```

### Search Stores by ZIP Code

```bash
curl -X POST http://127.0.0.1:8000/api/stores/search \
  -H "Content-Type: application/json" \
  -d '{
    "postal_code": "60601",
    "radius_miles": 10
  }'
```

### Create a Store

```bash
curl -X POST http://127.0.0.1:8000/api/admin/stores/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <access_token>" \
  -d '{
    "store_id": "S2001",
    "name": "North Store",
    "store_type": "regular",
    "status": "active",
    "latitude": 41.9001,
    "longitude": -87.6501,
    "address_street": "100 Main St",
    "address_city": "Chicago",
    "address_state": "IL",
    "address_postal_code": "60601",
    "address_country": "USA",
    "phone": "312-555-0100",
    "services": ["pickup", "pharmacy"],
    "hours": {
      "mon": "08:00-20:00",
      "tue": "08:00-20:00",
      "wed": "08:00-20:00",
      "thu": "08:00-20:00",
      "fri": "08:00-20:00",
      "sat": "09:00-18:00",
      "sun": "closed"
    }
  }'
```

### Import Stores from CSV

```bash
curl -X POST http://127.0.0.1:8000/api/admin/stores/import \
  -H "Authorization: Bearer <access_token>" \
  -F "file=@stores_50.csv"
```

### Read MongoDB Search Logs

```bash
curl http://127.0.0.1:8000/api/admin/activity/search-logs?limit=25 \
  -H "Authorization: Bearer <access_token>"
```

### Read MongoDB Audit Logs

```bash
curl http://127.0.0.1:8000/api/admin/activity/audit-logs?limit=25 \
  -H "Authorization: Bearer <access_token>"
```

## CSV Format

CSV import expects these headers in this order:

```text
store_id,name,store_type,status,latitude,longitude,address_street,address_city,address_state,address_postal_code,address_country,phone,services,hours_mon,hours_tue,hours_wed,hours_thu,hours_fri,hours_sat,hours_sun
```

Notes:

- `services` uses `|` as the separator, for example `pickup|pharmacy`.
- Hours use `HH:MM-HH:MM` or `closed`.
- `24:00` is accepted as a closing time.
- If any row is invalid, the import rolls back the full batch.

Allowed store types:

```text
flagship, regular, outlet, express
```

Allowed store statuses:

```text
active, inactive, temporarily_closed
```

Allowed services:

```text
pharmacy, pickup, returns, optical, photo_printing, gift_wrapping, automotive, garden_center
```

## Background Integrations

When `CACHE_BACKEND=memory`, cache and rate limits are stored in the running API process. When `CACHE_BACKEND=redis`, Redis is used with an in-memory fallback if Redis is unavailable.

Public store search is rate limited per client IP:

- 10 requests per minute
- 100 requests per hour

When `KAFKA_ENABLED=true`, auth, user, store, and CSV import events are written to the outbox table in the same database transaction and then published to Kafka. API requests attempt to publish a small batch immediately. The Celery worker can also publish pending events with the `outbox.publish_pending` task.

When `MONGO_ENABLED=true`, MongoDB stores flexible analytics documents that are useful for operational visibility and dashboards:

- `search_logs`: public search mode, original query, filters, resolved coordinates, result count, client IP, and timestamp
- `activity_logs`: auth/admin event type, actor, entity, event data, and timestamp

MongoDB writes happen after PostgreSQL commits and are best-effort. If MongoDB is unavailable, the core API request still succeeds and `/health` reports the MongoDB error. Recent logs are available to admins at `/api/admin/activity/search-logs` and `/api/admin/activity/audit-logs`.

## Testing

Run the full test suite:

```bash
python -m pytest
```

Run with coverage:

```bash
python -m pytest --cov=app
```

The tests use temporary SQLite databases through fixtures in `app/tests/conftest.py`, so PostgreSQL is not required for the test suite.

## Development Notes

- Keep local secrets in `.env`.
- Run `python -m pytest` before submitting changes.
- Admin endpoints require a valid bearer access token.
- Store deletes and user deletes are soft deletes: they mark records inactive instead of removing rows.
