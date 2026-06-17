# Store Locator API

Store Locator API is a FastAPI backend for searching retail store locations and managing store data. It supports public location search, JWT authentication, role-based admin access, user management, CSV store imports, geocoding, caching, and automated tests.

## Features

- Public store search by latitude/longitude, street address, or postal code
- Radius search with distance sorting
- Filters for services, store type, and currently open stores
- Address and postal-code geocoding with cache support
- JWT access tokens and refresh tokens
- Role-based access control for admin, marketer, and viewer users
- Admin store CRUD APIs
- Admin user management APIs
- CSV import with create/update behavior and rollback on invalid rows
- PostgreSQL support for local app usage
- SQLite-backed pytest fixtures for automated tests
- Optional Redis cache and rate limiter backend

## Project Structure

```text
app/
  main.py                  FastAPI app entry point
  api/                     HTTP route handlers
  core/                    config, security, permissions, rate limiting
  db/                      database base, session, SQL schema, seed script
  models/                  SQLAlchemy ORM models
  schemas/                 Pydantic request and response schemas
  services/                search, geocoding, cache, CSV import logic
  utils/                   distance and hours helpers
  tests/                   pytest test suite
```

For a detailed file-by-file explanation, see `PROJECT_STRUCTURE.md`.

## Requirements

- Python 3.11 or newer
- PostgreSQL for running the application locally
- Redis optional, only required when `CACHE_BACKEND=redis`
- Python dependencies listed in `requirements.txt`

Main libraries:

- FastAPI
- Uvicorn
- SQLAlchemy
- Pydantic and pydantic-settings
- PyJWT
- bcrypt
- geopy
- redis
- pytest

## Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a local environment file:

```bash
cp .env.example .env
```

Update `.env` with values for your local machine. The application reads these settings:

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

GEOCODER_PROVIDER=nominatim
GEOCODER_USER_AGENT=store-locator-app
SEARCH_RESULTS_LIMIT=100
```

## Database

The app uses SQLAlchemy models and includes a PostgreSQL schema file at:

```text
app/db/schema.sql
```

Create the configured database/schema in PostgreSQL, then either run the SQL file manually or let the seed script create tables from SQLAlchemy metadata.

Seed default users:

```bash
python -m app.db.insert_data
```

Default seeded accounts:

| Email | Password | Role |
| --- | --- | --- |
| `admin@test.com` | `Password123!` | `admin` |
| `marketer@test.com` | `Password123!` | `marketer` |
| `viewer@test.com` | `Password123!` | `viewer` |

## Run the App

Start the development server:

```bash
.venv/bin/uvicorn app.main:app --reload
```

The API will be available at:

```text
http://127.0.0.1:8000
```

Interactive API docs:

```text
http://127.0.0.1:8000/docs
```

Health check:

```bash
curl http://127.0.0.1:8000/health
```

## Usage Examples

### Login

```bash
curl -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@test.com","password":"Password123!"}'
```

Response:

```json
{
  "access_token": "...",
  "refresh_token": "...",
  "token_type": "bearer"
}
```

Use the access token for protected admin endpoints:

```bash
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

### Search Stores by Postal Code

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

CSV files must match the expected headers used by `app/services/csv_import.py`.

```bash
curl -X POST http://127.0.0.1:8000/api/admin/stores/import \
  -H "Authorization: Bearer <access_token>" \
  -F "file=@stores_50.csv"
```

## Main API Routes

| Method | Path | Description | Auth |
| --- | --- | --- | --- |
| `GET` | `/` | Root greeting | No |
| `GET` | `/health` | App, database, and cache health | No |
| `POST` | `/api/auth/login` | Login and receive access/refresh tokens | No |
| `POST` | `/api/auth/refresh` | Receive a new access token | No |
| `POST` | `/api/auth/logout` | Revoke a refresh token | No |
| `POST` | `/api/stores/search` | Public store search | No |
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

## CSV Format

CSV import expects these headers in this exact order:

```text
store_id,name,store_type,status,latitude,longitude,address_street,address_city,address_state,address_postal_code,address_country,phone,services,hours_mon,hours_tue,hours_wed,hours_thu,hours_fri,hours_sat,hours_sun
```

Notes:

- `services` uses `|` as the separator, for example `pickup|pharmacy`.
- Hours use `HH:MM-HH:MM` or `closed`.
- `24:00` is accepted as a closing time.
- If any row is invalid, the import rolls back the full batch.

Sample datasets:

- `stores_50.csv`
- `stores_1000.csv`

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

## Rate Limiting and Cache

Public store search is rate limited by client IP:

- 10 requests per minute
- 100 requests per hour

By default, the app uses in-memory cache and in-memory rate limiting:

```env
CACHE_BACKEND=memory
```

To use Redis:

```env
CACHE_BACKEND=redis
REDIS_URL=redis://localhost:6379/0
```

## Geocoding

Address and postal-code search use geopy with the Nominatim provider. Geocoding results are cached for 30 days. If the geocoder times out or is unavailable, the API returns an appropriate error response.

## Documentation Files

- `PROJECT_STRUCTURE.md`: file-by-file project structure explanation
- `API_CODE_MAPPING.md`: API and code mapping notes
- `SYSTEM_FLOW.md`: system flow notes
- `DETAILED_CODE_GUIDE.md`: detailed code walkthrough
- `DETAILED_CODE_GUIDE_ZH.md`: Chinese detailed code walkthrough
- `BUILD_STEPS.md`: original implementation/build checklist

## Development Notes

- Keep secrets out of `.env.example`; use `.env` for local secret values.
- Run `python -m pytest` before submitting changes.
- Admin endpoints require a valid bearer access token.
- Store deletes and user deletes are soft deletes: they mark records inactive instead of removing rows.
