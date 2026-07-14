# Garden Dashboard

A self-hosted garden management web app designed to run on a Raspberry Pi. Tracks garden beds, plant placements in an inches-based coordinate space, soil moisture readings, fertilizer logs, and provides rule-based care recommendations driven by real weather data. No AI, no cloud sync — all data stays on your local network.

---

## Table of Contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [Tech Stack](#3-tech-stack)
4. [Directory Structure](#4-directory-structure)
5. [Core Components](#5-core-components)
6. [Data Model](#6-data-model)
7. [API Reference](#7-api-reference)
8. [Authentication & Authorization](#8-authentication--authorization)
9. [Security Measures](#9-security-measures)
10. [Testing](#10-testing)
11. [Local Development Setup](#11-local-development-setup)
12. [Deployment](#12-deployment)
13. [Known Limitations & Future Work](#13-known-limitations--future-work)

---

## 1. Overview

Garden Dashboard is a single-family, self-hosted web application. A household can register one or more user accounts. Each user manages their own set of garden beds, each of which is a named space containing plant placements in an inches-based CAD coordinate system.

The app answers three questions:
- **What's in my garden?** — bed layout, plant positions, planted dates
- **What does my garden need?** — care recommendations (water now, fertilize soon, frost risk, heat stress, zone mismatch) derived from soil moisture readings, fertilizer history, and OWM weather forecasts
- **What is the weather doing?** — current conditions and a 7-day forecast from OpenWeatherMap, with zone-adjusted frost and heat-stress alerts

The backend is a FastAPI JSON API; the frontend is a React SPA that talks exclusively to that API. There is no server-side rendering.

---

## 2. Architecture

### Mermaid diagram

```mermaid
graph TD
    subgraph Browser
        FE["React SPA\n(Vite build / index.html)"]
    end

    subgraph "Raspberry Pi (port 443, TLS)"
        UV["uvicorn\n(ASGI server)"]
        MW["SecurityHeadersMiddleware\n(ASGI, wraps everything)"]
        CORS["CORSMiddleware\n(origin allowlist)"]
        API["FastAPI app\n(routers, Depends, Pydantic)"]
        DB["SQLite\n(garden.db)"]
        CACHE["WeatherCache\n(in-process, 1 h TTL)"]
    end

    subgraph "External"
        OWM["OpenWeatherMap\nOne Call 3.0 + Geocoding"]
    end

    FE -->|"HTTPS /api/*\ncookie + CSRF header"| UV
    UV --> MW
    MW --> CORS
    CORS --> API
    API -->|"SQLAlchemy ORM"| DB
    API -->|"cache miss"| CACHE
    CACHE -->|"httpx + HMAC headers"| OWM
    OWM -->|"JSON"| CACHE
    CACHE -->|"WeatherResponse"| API
    API -->|"JSON response"| FE
```

### Request lifecycle

1. The browser sends a request to `https://<pi-ip>/api/<path>`. The httpOnly `access_token` cookie is sent automatically by the browser. For mutating requests (POST/PUT/PATCH/DELETE outside `/auth/`), the frontend also attaches an `X-CSRF-Token` header carrying the value read from the readable `csrf_token` cookie.
2. uvicorn hands the ASGI scope to `SecurityHeadersMiddleware`, which intercepts the `http.response.start` message on the way back out to inject security headers on *every* response (including 500s that bypass FastAPI's exception handlers).
3. `CORSMiddleware` checks the `Origin` header against `settings.allowed_origins_list` and either adds CORS headers or blocks the request.
4. FastAPI routes the request to the matching router. Almost every route has `Depends(get_current_user)`, which reads the httpOnly `access_token` cookie, decodes and verifies the JWT (signature, expiry, and token version), and fetches the `User` row from SQLite.
5. The route handler runs its business logic, calling SQLAlchemy for DB operations and the weather service when needed.
6. Pydantic serialises the response, and the middleware injects security headers before bytes hit the wire.

### Why this structure

- **Single-process, single-worker** — appropriate for a home Pi serving 1–5 users; no need for a Redis cache, message queue, or load balancer.
- **SQLite** — zero administration, survives Pi reboots cleanly. The FK pragma is enabled per-connection via a SQLAlchemy event listener (`backend/app/database.py:11`).
- **Frontend served separately** — the frontend is a static build (`frontend/dist/`) served by the operator's choice of web server or directly from the filesystem. In development, Vite's dev server proxies `/api` to uvicorn on port 8000 (`frontend/vite.config.ts:9`).
- **No router library** — the SPA uses plain `useState` in `App.tsx` to switch between views. This keeps the bundle small and avoids URL-routing complexity for a three-page app.

---

## 3. Tech Stack

### Backend

| Package | Version | Role in this project |
|---------|---------|----------------------|
| **Python** | 3.14 (venv) | Runtime; 3.11+ required (Raspberry Pi OS Bookworm ships 3.11) |
| **FastAPI** | 0.137.1 | HTTP routing, dependency injection, OpenAPI schema generation |
| **uvicorn[standard]** | 0.49.0 | ASGI server; runs with `--ssl-certfile/--ssl-keyfile` in production |
| **SQLAlchemy** | 2.0.51 | ORM, query builder, connection pooling; used in the new 2.0 `mapped_column` style |
| **Alembic** | 1.18.4 | Schema migrations; `render_as_batch=True` for SQLite ALTER TABLE compatibility |
| **Pydantic** | 2.13.4 | Request/response validation and serialisation; v2 `field_validator`/`model_validator` |
| **pydantic-settings** | 2.14.1 | Loads `.env` into typed `Settings` object with startup validation |
| **python-dotenv** | 1.2.2 | `.env` parsing for `rotate_keys.py` and migration env |
| **bcrypt** | 5.0.0 | Password hashing; `gensalt()` generates a fresh salt per hash |
| **python-jose[cryptography]** | 3.5.0 | JWT encode/decode (HS256); `decode_access_token` raises `JWTError` on expiry |
| **cryptography** | 49.0.0 | Provides `Fernet` (AES-128-CBC + HMAC-SHA256) for at-rest API key encryption |
| **httpx** | 0.28.1 | Async HTTP client for OpenWeatherMap calls; also the test client via Starlette |
| **pytest** | 9.1.0 | Test runner |
| **pytest-asyncio** | 1.4.0 | `asyncio_mode = auto` — all `async def` tests run under asyncio |

### Frontend

| Package | Version | Role |
|---------|---------|------|
| **React** | 19.2.6 | UI; `StrictMode` enabled |
| **TypeScript** | 6.0.2 | Static typing throughout |
| **Vite** | 8.0.12 | Dev server with `/api` proxy; production `tsc -b && vite build` |
| **@vitejs/plugin-react** | 6.0.1 | Babel-based React fast refresh |
| **eslint** | 10.3.0 | Linting; `react-hooks` and `react-refresh` plugins |

No state management library (Zustand, Redux, etc.) is used. Each page component manages its own state with `useState`/`useEffect`.

---

## 4. Directory Structure

```
garden-dashboard/
├── README.md
├── .gitignore
│
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory: CORS, middleware, routers, lifespan
│   │   ├── config.py                # pydantic-settings Settings class; validates keys at import
│   │   ├── database.py              # SQLAlchemy engine, FK pragma, SessionLocal, get_db()
│   │   ├── startup.py               # Pre-flight TLS file existence check (production guard)
│   │   ├── signing.py               # HMAC-SHA256 RequestSigner (sign + verify + nonce store)
│   │   ├── logging_config.py        # Rotating file + console handlers; _SensitiveDataFilter
│   │   │
│   │   ├── auth/
│   │   │   ├── hashing.py           # bcrypt hash/verify/dummy_verify (timing attack defence)
│   │   │   └── jwt_utils.py         # create_access_token / decode_access_token (python-jose)
│   │   │
│   │   ├── middleware/
│   │   │   └── security_headers.py  # Pure ASGI middleware; injects headers + catches 500s
│   │   │
│   │   ├── dependencies/
│   │   │   ├── auth.py              # get_current_user (JWT → DB → User)
│   │   │   ├── bed.py               # get_user_bed (ownership check → 404 if not owner)
│   │   │   └── signing.py           # require_signed_request(signer) FastAPI dependency factory
│   │   │
│   │   ├── models/
│   │   │   ├── user.py              # User ORM model
│   │   │   ├── bed.py               # Bed ORM model
│   │   │   ├── plant.py             # Plant ORM model (seed catalog)
│   │   │   ├── plant_placement.py   # PlantPlacement ORM model (CAD inches position)
│   │   │   ├── moisture_reading.py  # MoistureReading ORM model
│   │   │   ├── rainfall_log.py      # RainfallLog ORM model
│   │   │   └── fertilizer_log.py    # FertilizerLog ORM model
│   │   │
│   │   ├── schemas/
│   │   │   ├── auth.py              # LoginRequest, RegisterRequest, UserResponse
│   │   │   ├── garden.py            # BedCreate/Update/Response, PlacementCreate/Update/Response
│   │   │   ├── plant.py             # PlantResponse
│   │   │   ├── moisture.py          # MoistureCreate, MoistureResponse
│   │   │   ├── rainfall.py          # RainfallLogCreate, RainfallLogResponse
│   │   │   ├── fertilizer_log.py    # FertilizerLogCreate, FertilizerLogResponse
│   │   │   ├── settings.py          # SettingsResponse, SettingsPatchRequest, VALID_ZONES
│   │   │   ├── weather.py           # WeatherResponse, CurrentConditions, ForecastDay
│   │   │   ├── recommendations.py   # Recommendation, PlacementRecommendations, BedRecommendations
│   │   │   └── dashboard.py         # DashboardResponse, BedSummary, MoistureSummary
│   │   │
│   │   ├── routers/
│   │   │   ├── auth.py              # POST /auth/register, POST /auth/login, GET /auth/me
│   │   │   ├── garden.py            # CRUD for /beds and /beds/{id}/placements
│   │   │   ├── plants.py            # GET /plants, GET /plants/{id}
│   │   │   ├── moisture.py          # POST/GET /beds/{id}/moisture, GET /beds/{id}/moisture/latest
│   │   │   ├── rainfall.py          # POST/GET /beds/{id}/rainfall
│   │   │   ├── fertilizer_log.py    # POST/GET/DELETE /beds/{bed}/placements/{p}/fertilizer-logs
│   │   │   ├── weather.py           # GET /weather
│   │   │   ├── recommendations.py   # GET /recommendations
│   │   │   ├── settings.py          # GET/PATCH /settings
│   │   │   └── dashboard.py         # GET /dashboard (single aggregated response)
│   │   │
│   │   ├── recommendations/
│   │   │   ├── engine.py            # Pure rule functions (no I/O): watering, frost, heat, fertilizer, zone
│   │   │   └── service.py           # DB queries + weather fetch + engine; compute_recommendations()
│   │   │
│   │   ├── weather/
│   │   │   ├── service.py           # Key resolution, cache lookup, OWM dispatch
│   │   │   ├── owm.py               # httpx client: geocoding → One Call 3.0 → WeatherResponse
│   │   │   ├── cache.py             # Thread-safe WeatherCache (dict, 1 h TTL)
│   │   │   ├── frost.py             # Zone-number → frost alert threshold °F lookup table
│   │   │   └── heat.py              # Zone-number → heat stress alert threshold °F lookup table
│   │   │
│   │   ├── sensors/
│   │   │   ├── base.py              # MoistureSensor ABC (read() + source_name)
│   │   │   └── manual.py            # ManualSensor stub (read() returns None; source="manual")
│   │   │
│   │   └── seed/
│   │       └── plants.py            # 31-plant catalog; idempotent seed_plants(db) called at startup
│   │
│   ├── migrations/
│   │   ├── env.py                   # Alembic env; loads DATABASE_URL from Settings
│   │   ├── script.py.mako           # Migration template
│   │   └── versions/
│   │       ├── 19aacb750444_initial_schema.py       # Adds moisture_readings.source column
│   │       ├── a1e374062d82_add_user_location.py    # Adds users.location column
│   │       ├── 694107b5b327_add_plant_frost_sensitive.py  # Adds plants.frost_sensitive column
│   │       └── 4db54b5f92e1_add_heat_sensitive_to_plants_and_.py  # Adds plants.heat_sensitive + rainfall_logs table
│   │
│   ├── tests/
│   │   ├── conftest.py              # Sets ENV/SECRET_KEY/JWT_SECRET_KEY/etc before any import
│   │   ├── test_auth.py             # 40+ tests: register, login, lockout, protected routes
│   │   ├── test_security_foundation.py  # Security headers, CORS, global error handler
│   │   ├── test_signing.py          # 50+ tests: sign, verify, replay, FastAPI dependency
│   │   ├── test_deployment.py       # Settings validation, startup check, systemd file assertions
│   │   ├── test_rotate_keys.py      # Key rotation: no-op, single, multi, MultiFernet, errors
│   │   ├── test_garden.py           # Bed/placement CRUD, auth, cross-user isolation
│   │   ├── test_plants.py           # Plant catalog listing and zone filtering
│   │   ├── test_moisture.py         # Moisture submit, list, latest; input validation
│   │   ├── test_fertilizer_log.py   # Fertilizer log CRUD and ownership
│   │   ├── test_recommendations.py  # Recommendation engine rules and service
│   │   ├── test_dashboard.py        # Dashboard aggregation
│   │   ├── test_weather.py          # OWM integration, cache, frost, key priority
│   │   ├── test_heat.py             # Zone-number → heat stress alert threshold lookup
│   │   ├── test_settings.py         # Settings read/patch, zone/location/api_key
│   │   └── test_models.py           # ORM model integrity checks
│   │
│   ├── deploy/
│   │   └── garden.service           # systemd unit file for Pi deployment
│   ├── rotate_keys.py               # Three-phase Fernet key rotation CLI
│   ├── requirements.txt             # Pinned Python dependencies
│   ├── alembic.ini                  # Alembic config (DATABASE_URL loaded dynamically)
│   ├── pytest.ini                   # testpaths=tests, asyncio_mode=auto
│   ├── .env.example                 # Template for .env; all vars documented inline
│   └── garden.db                    # SQLite database (gitignored in production)
│
└── frontend/
    ├── src/
    │   ├── main.tsx                 # React StrictMode root mount
    │   ├── App.tsx                  # Root component: token state, page routing (useState)
    │   ├── api/
    │   │   ├── client.ts            # apiFetch() wrapper: auth header, 401 auto-logout
    │   │   ├── auth.ts              # login(), register()
    │   │   ├── garden.ts            # beds + placements + plant catalog
    │   │   ├── moisture.ts          # submitReading(), listReadings(), getLatestReading()
    │   │   ├── fertilizer.ts        # listFertilizerLogs(), createFertilizerLog(), deleteFertilizerLog()
    │   │   ├── settings.ts          # getSettings(), patchSettings()
    │   │   ├── weather.ts           # getWeather()
    │   │   └── dashboard.ts         # getDashboard()
    │   └── components/
    │       ├── LoginPage.tsx         # Username/password form
    │       ├── RegisterPage.tsx      # Registration form
    │       ├── DashboardPage.tsx     # Main view: weather, recommendations, bed summaries + moisture log
    │       ├── GardenPage.tsx        # Bed list + per-bed placement editor
    │       ├── BedCard.tsx           # Per-bed grid editor: add/move/remove plants
    │       ├── SettingsPage.tsx      # Zone, location, OWM API key
    │       ├── WeatherWidget.tsx     # Current conditions + 7-day forecast strip
    │       ├── MoistureWidget.tsx    # Historical moisture chart for a bed
    │       └── FertilizerLogPanel.tsx  # Fertilizer log list + add form
    ├── index.html                   # Vite entry point
    ├── vite.config.ts               # /api proxy → http://localhost:8000
    ├── package.json                 # React 19, TypeScript 6, Vite 8
    └── dist/                        # Production build output (gitignored)
```

---

## 5. Core Components

### `app/main.py` — Application factory

Defines the FastAPI app with a lifespan context manager that:
1. Calls `setup_logging()` (rotating file + console, with sensitive-field filter)
2. Calls `check_production_https(settings)` — raises `RuntimeError` if production and cert files are missing
3. Creates all SQLAlchemy tables via `Base.metadata.create_all(bind=engine)`
4. Seeds the plant catalog via `seed_plants(db)`

Middleware registration order (outer → inner):
- `SecurityHeadersMiddleware` (registered second, executes first in ASGI wrapping order)
- `CORSMiddleware` (registered first, executes second)

The `RequestValidationError` handler strips the Pydantic `input` field (which contains the raw submitted value) before logging, so passwords and API keys never appear in logs. It returns the generic string `"Invalid request data."` to the client.

In production (`ENV=production`): `/docs`, `/redoc`, and `/test-crash` are all absent.

### `app/config.py` — Settings

`Settings(BaseSettings)` loads from `.env` and validates at startup:
- `SECRET_KEY` and `JWT_SECRET_KEY` must be ≥ 32 characters.
- `FIELD_ENCRYPTION_KEY` must be one or more valid Fernet keys (comma-separated for rotation). The `fernet` property returns a `MultiFernet` so the first key encrypts new data and all keys can decrypt.
- When `ENV=production`, `SSL_CERTFILE` and `SSL_KEYFILE` must both be non-empty (enforced by `model_validator`).
- `allowed_origins_list` parses the comma-separated `ALLOWED_ORIGINS` string into a list.

The module-level singleton `settings = Settings()` is imported everywhere. If any validation fails the process exits before FastAPI starts serving.

### `app/database.py` — Database session

- A SQLAlchemy `event.listens_for(Engine, "connect")` listener runs `PRAGMA foreign_keys=ON` on every new SQLite connection, enabling FK enforcement that SQLite turns off by default.
- `get_db()` is a FastAPI dependency that yields a `SessionLocal` and closes it in the `finally` block.

### `app/auth/hashing.py` — Password security

`hash_password` calls `bcrypt.hashpw` with a fresh `gensalt()` per hash. `dummy_verify` runs a bcrypt comparison against a module-level dummy hash `_DUMMY_HASH` and is called on the unknown-username login path to normalise response timing and prevent enumeration.

### `app/auth/jwt_utils.py` — JWT

Tokens contain `sub` (user ID as string), `exp`, `iat`, and `type: "access"`. Algorithm is HS256; expiry defaults to 60 minutes. `decode_access_token` raises `JWTError` on invalid signature or expiry; the caller (`dependencies/auth.py`) catches it and raises HTTP 401.

### `app/middleware/security_headers.py` — Security headers

A pure ASGI class (not a Starlette middleware subclass) that intercepts the `http.response.start` message and mutates its headers. It also wraps the inner app in a `try/except Exception` to catch unhandled exceptions that would otherwise bypass header injection via `ServerErrorMiddleware`.

### `app/signing.py` — HMAC request signing

`RequestSigner` produces and verifies four-header HMAC-SHA256 signatures:
- `X-Timestamp` (UTC epoch int)
- `X-Key-Id` (signer identity)
- `X-Nonce` (32-char hex, `secrets.token_hex(16)`)
- `X-Signature` (SHA-256 HMAC hex of `"METHOD:ts:endpoint:key_id:nonce"`)

Verification order: key_id → timestamp parse → timestamp window (±60 s) → constant-time HMAC compare → nonce (replay check). The nonce store is only updated on cryptographically valid signatures to prevent nonce-exhaustion attacks. The store is a thread-safe `dict` with per-nonce expiry.

### `app/recommendations/engine.py` — Recommendation rules

All functions are pure: they take data as arguments, return `list[Recommendation]`, and have no I/O. Rules:
- **`watering_recs`**: moisture below threshold → `"water"` (high); suppressed to `"no_water_rain"` (low) if rain expected in next 2 days **OR** enough rain has actually been logged recently. A day counts as "rain expected" if its description mentions rain (`_is_rain`) **OR** `precip_mm > 1.0` **OR** `pop >= 0.5` (the two numeric thresholds are AUTHOR-DEFINED starting values, tunable later). Actual rainfall: the caller (service layer) sums `RainfallLog.rainfall_in` per bed over a trailing `RAINFALL_LOOKBACK_DAYS` window and passes the total in as `recent_rainfall_in`; if it exceeds `RAINFALL_SUPPRESSION_THRESHOLD_IN`, watering is suppressed (AUTHOR-DEFINED: 2-day window, 0.25in threshold, tunable later). If both forecasted rain and enough logged rainfall apply, only one `"no_water_rain"` rec is returned — the logged-rainfall message takes priority since it's a fact rather than a prediction.
- **`frost_recs`**: plant is `frost_sensitive` and forecast shows frost in next 3 days → `"cover_frost"` (high)
- **`heat_recs`**: plant is `heat_sensitive` and forecast shows heat risk (`heat_risk`, i.e. `max_f >= heat_threshold_f`) in next 3 days → `"heat_stress"` (high)
- **`fertilizer_recs`**: no history or `days_since >= interval` → `"fertilize"` (medium)
- **`zone_recs`**: user zone outside `[zone_min, zone_max]` → `"zone_warning"` (low)

### `app/recommendations/service.py` — Recommendation service

`get_recommendations_for_user` loads beds + placements + plants in a single `selectinload` query, then calls `_latest_moisture_per_bed`, `_recent_rainfall_per_bed`, and `_latest_fertilizer_per_placement` (each uses a grouped-query for O(1) round trips regardless of record count), then fetches weather. `_recent_rainfall_per_bed` sums `RainfallLog.rainfall_in` per bed over the trailing `engine.RAINFALL_LOOKBACK_DAYS` window (imported from the engine rather than hardcoded) and returns a `{bed_id: total_inches}` map; beds with no logs in the window are simply absent, and callers default to `0.0`. `compute_recommendations` is the pure combiner that calls `engine.generate_recommendations` per placement, passing each bed's `recent_rainfall_in` total alongside moisture, fertilizer history, and forecast.

`GET /dashboard` reuses `compute_recommendations` directly to avoid a second round of DB queries — it fetches all the same data in parallel with the dashboard bed query.

### `app/weather/` — Weather subsystem

Key resolution priority (in `service.py`):
1. User's personal OWM key, decrypted from `users.encrypted_api_key` via Fernet
2. Server-level `OPENWEATHER_API_KEY` from `.env`
3. `None` → returns `WeatherResponse(available=False, reason="no_key")`

`owm.py` makes two sequential calls: geocoding API (location string → lat/lon) then One Call 3.0 (current + 8-day daily). All outbound requests carry HMAC signing headers via `_signer` (though OWM ignores them — the signing discipline is applied uniformly to all external calls). The timeout is 10 s. Any exception is caught by the service layer and returned as `available=False, reason="api_error"`.

`cache.py` is an in-process, thread-safe `dict`-backed cache with a 1-hour TTL keyed by user ID. It survives concurrent requests within a single process but does not survive restarts.

### `app/sensors/` — Sensor abstraction

`MoistureSensor` is an ABC with `read(bed_id)` and `source_name`. The module-level `_active` is a `ManualSensor` instance. To add a hardware sensor (e.g. Xiaomi Mi Flora BLE), implement the ABC and call `set_sensor(your_sensor)` at startup. The moisture router calls `get_sensor().source_name` to tag each stored reading.

### `rotate_keys.py` — Fernet key rotation

Three-phase atomic rotation script (see [Fernet key rotation](#fernet-key-rotation-1) for operational details):
1. Writes `NEW,OLD` to `.env` — app can now decrypt both
2. Re-encrypts all `users.encrypted_api_key` rows in a single DB transaction
3. Writes only `NEW` to `.env` — old key is retired

Writes to `.env` use `os.replace()` on a `.tmp` sibling for atomicity.

---

## 6. Data Model

All tables are defined in `backend/app/models/`. SQLite FK cascade is enforced via the `PRAGMA foreign_keys=ON` listener.

### `users`

```
id                   INTEGER  PK
username             VARCHAR(50)  UNIQUE NOT NULL
hashed_password      VARCHAR(255) NOT NULL       -- bcrypt output
zone                 VARCHAR(10)  NOT NULL DEFAULT '6a'   -- USDA zone e.g. "6a"
location             VARCHAR(200) NULLABLE        -- city/region for OWM geocoding
is_active            BOOLEAN     NOT NULL DEFAULT TRUE
encrypted_api_key    TEXT        NULLABLE        -- Fernet(personal OWM key); never returned to client
failed_login_attempts INTEGER   NOT NULL DEFAULT 0
locked_until         DATETIME    NULLABLE        -- UTC; NULL when not locked
created_at           DATETIME    NOT NULL
```

`encrypted_api_key` is stored as base64-encoded Fernet ciphertext. The `SettingsResponse` schema exposes only `has_api_key: bool` — the key itself is never serialised into any response.

### `beds`

```
id             INTEGER  PK
user_id        INTEGER  FK→users.id  ON DELETE CASCADE  NOT NULL  INDEX
name           VARCHAR(200) NOT NULL
width_inches   FLOAT    NOT NULL   CHECK (width_inches > 0)
height_inches  FLOAT    NOT NULL   CHECK (height_inches > 0)
x_inches       FLOAT    NOT NULL   DEFAULT 0.0
y_inches       FLOAT    NOT NULL   DEFAULT 0.0
notes          TEXT     NULLABLE
created_at     DATETIME NOT NULL
```

### `plants` (seed catalog — read-only at runtime)

```
id                      INTEGER PK
name                    VARCHAR(100) UNIQUE NOT NULL  INDEX
days_between_watering   INTEGER NOT NULL
moisture_threshold      INTEGER NOT NULL  -- soil moisture % below which watering triggers
fertilizer_type         VARCHAR(50) NOT NULL  -- "balanced"|"nitrogen-rich"|"phosphorus-rich"|"light"|"none"
fertilizer_interval_days INTEGER NOT NULL  -- 0 when fertilizer_type="none"
zone_min                VARCHAR(10) NOT NULL  -- USDA zone string e.g. "3a"
zone_max                VARCHAR(10) NOT NULL
frost_sensitive         BOOLEAN NOT NULL DEFAULT FALSE  -- killed/damaged by frost in growing season
heat_sensitive          BOOLEAN NOT NULL DEFAULT FALSE  -- vulnerable to heat stress during hot spells
notes                   TEXT NOT NULL DEFAULT ''
```

The seed catalog is 31 plants spanning zones 3a–11b. `frost_sensitive=True` (16 of 31) for plants killed/damaged by frost, e.g. tomatoes, peppers, basil, cucumbers, summer squash. `frost_sensitive=False` (15 of 31) for cool-season or frost-hardy plants, e.g. spinach, lettuce, carrots, peas, lavender. `heat_sensitive=True` (10 of 31) for plants that bolt, stress, or perform poorly in hot weather: spinach, lettuce, peppers, tomatoes, beets, runner beans, green beans, radish, nasturtiums, peas — AUTHOR-DEFINED judgment calls (see `app/seed/plants.py`) that are independent of `frost_sensitive`; e.g. peppers and tomatoes are both frost-sensitive *and* heat-sensitive, while beets, radish, and peas are heat-sensitive but frost-hardy. `heat_sensitive=False` (21 of 31) for the remaining heat-tolerant plants.

### `plant_placements`

```
id             INTEGER  PK
bed_id         INTEGER  FK→beds.id  ON DELETE CASCADE  NOT NULL  INDEX
plant_id       INTEGER  FK→plants.id  NOT NULL
x_inches       FLOAT    NOT NULL   DEFAULT 0.0
y_inches       FLOAT    NOT NULL   DEFAULT 0.0
width_inches   FLOAT    NOT NULL   CHECK (width_inches > 0)
height_inches  FLOAT    NOT NULL   CHECK (height_inches > 0)
shape          VARCHAR(20) NOT NULL DEFAULT 'rectangle'  CHECK (shape IN ('rectangle', 'circle'))
planted_date   DATE     NOT NULL
notes          TEXT     NULLABLE
created_at     DATETIME NOT NULL
```

### `moisture_readings`

```
id           INTEGER  PK
bed_id       INTEGER  FK→beds.id  ON DELETE CASCADE  NOT NULL  INDEX
moisture_pct FLOAT    NOT NULL   -- [0.0, 100.0]
source       VARCHAR(50) NOT NULL DEFAULT 'manual'  -- "manual" or sensor identifier
read_at      DATETIME NOT NULL   -- user-supplied or server time at submission
created_at   DATETIME NOT NULL
```

`read_at` is validated by `MoistureCreate` to not be more than 5 minutes in the future.

### `rainfall_logs`

```
id           INTEGER  PK
bed_id       INTEGER  FK→beds.id  ON DELETE CASCADE  NOT NULL  INDEX
rainfall_in  FLOAT    NOT NULL   -- rainfall amount in inches
source       VARCHAR(50) NOT NULL DEFAULT 'manual'  -- "manual" or weather source identifier
logged_at    DATETIME NOT NULL   -- date/time the rainfall occurred
created_at   DATETIME NOT NULL
```

### `fertilizer_logs`

```
id             INTEGER  PK
placement_id   INTEGER  FK→plant_placements.id  ON DELETE CASCADE  NOT NULL  INDEX
applied_date   DATE     NOT NULL
product_name   VARCHAR(200) NOT NULL
quantity       FLOAT    NULLABLE
unit           VARCHAR(20)  NULLABLE   -- e.g. "g", "oz", "tbsp"
notes          TEXT     NULLABLE
created_at     DATETIME NOT NULL
```

### `containers`

```
id             INTEGER  PK
user_id        INTEGER  FK→users.id  ON DELETE CASCADE  NOT NULL  INDEX
name           VARCHAR(200) NOT NULL
plant_id       INTEGER  FK→plants.id  NULLABLE          -- NULL = empty/unplanted pot
planted_date   DATE     NULLABLE                        -- only meaningful when plant_id is set
shape          VARCHAR(20)  NOT NULL DEFAULT 'rectangle'
               CHECK(shape IN ('rectangle', 'circle'))
x_inches       FLOAT    NOT NULL DEFAULT 0
y_inches       FLOAT    NOT NULL DEFAULT 0
width_inches   FLOAT    NOT NULL  CHECK(width_inches > 0)
height_inches  FLOAT    NOT NULL  CHECK(height_inches > 0)
               -- for circle shape, width/height represent the bounding square (diameter)
notes          TEXT     NULLABLE
created_at     DATETIME NOT NULL
```

Containers are freestanding pots/planters that are not tied to any Bed. They get their own position on the whole-garden canvas (canvas UI is a future feature; this table is data-layer only).

### Entity relationships

```
User  1──* Bed
User  1──* Container
Bed   1──* PlantPlacement
Plant *──* PlantPlacement   (many beds can contain the same plant species)
Plant 0──* Container        (optional; a container may be empty)
PlantPlacement 1──* MoistureReading  (via Bed, one reading per bed not per plant)
Bed   1──* RainfallLog        (one rainfall log per bed, not per plant)
PlantPlacement 1──* FertilizerLog
```

Note: `MoistureReading` is scoped to a `Bed`, not a `PlantPlacement`. A single moisture reading applies to the entire bed. The recommendation engine uses the latest reading per bed when evaluating all plants in that bed.

### Schema evolution (Alembic migrations)

| Revision | Change |
|----------|--------|
| `19aacb750444` | Added `moisture_readings.source` (server_default `'manual'`) |
| `a1e374062d82` | Added `users.location` (nullable) |
| `694107b5b327` | Added `plants.frost_sensitive` (server_default `0`); backfilled 16 frost-sensitive plants |
| `05bf360c2f26` | Added `users.token_version` for session revocation |
| `4db54b5f92e1` | Added `plants.heat_sensitive` (server_default `0`); created `rainfall_logs` table |
| `d6a60869882b` | Added `containers` table (freestanding pots/planters, data-layer only) |
| `783b7eac7150` | Migrated `beds` and `plant_placements` from grid_row/grid_col to inches-based CAD coordinates |
| `431e375d40c7` | Data only, no schema change; backfilled 10 heat-sensitive plants |

The initial schema (before migrations) was created via `Base.metadata.create_all()` in the app lifespan. Alembic's `render_as_batch=True` is required because SQLite does not support `ALTER TABLE ADD COLUMN` with constraints in-place; batch mode drops and recreates the table.

---

## 7. API Reference

All routes return JSON. Auth-required routes rely on the httpOnly `access_token` cookie sent automatically by the browser; mutating requests outside `/auth/` also require an `X-CSRF-Token` header matching the `csrf_token` cookie. Validation errors return HTTP 422 with body `{"detail": "Invalid request data."}` — the specific field errors are logged server-side only.

### System

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/health` | No | Returns `{"status": "ok"}` |

### Auth (`/auth`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `POST` | `/auth/register` | No | `{username, password}` | `201 UserResponse` |
| `POST` | `/auth/login` | No | `{username, password}` | `200 UserResponse` |
| `POST` | `/auth/logout` | Yes | — | `200 {"detail": "Logged out."}` |
| `GET` | `/auth/me` | Yes | — | `200 UserResponse` |

**`RegisterRequest`** validation: username 3–50 chars, `[A-Za-z0-9_-]+` only; password 8–128 chars.

**`LoginRequest`** validation: username ≤ 50 chars, password ≤ 128 chars (no complexity check on login).

**`UserResponse`**: `{id, username, zone, created_at}`. No password hash, no API key, no is_active.

All auth errors return `"Invalid credentials."` — lockout state is indistinguishable from wrong password.

### Plants (`/plants`)

| Method | Path | Auth | Notes |
|--------|------|------|-------|
| `GET` | `/plants` | Yes | Optional `?zone=6a` query param filters to zone-compatible plants |
| `GET` | `/plants/{plant_id}` | Yes | |

**`PlantResponse`**: `{id, name, days_between_watering, moisture_threshold, fertilizer_type, fertilizer_interval_days, zone_min, zone_max, frost_sensitive, heat_sensitive, notes}`.

Invalid `zone` query param returns 422.

### Garden (`/beds`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `POST` | `/beds` | Yes | `BedCreate` | `201 BedResponse` |
| `GET` | `/beds` | Yes | — | `200 list[BedResponse]` |
| `PUT` | `/beds/{bed_id}` | Yes | `BedUpdate` | `200 BedResponse` |
| `DELETE` | `/beds/{bed_id}` | Yes | — | `204` |
| `POST` | `/beds/{bed_id}/placements` | Yes | `PlacementCreate` | `201 PlacementResponse` |
| `GET` | `/beds/{bed_id}/placements` | Yes | — | `200 list[PlacementResponse]` |
| `PUT` | `/beds/{bed_id}/placements/{placement_id}` | Yes | `PlacementUpdate` | `200 PlacementResponse` |
| `DELETE` | `/beds/{bed_id}/placements/{placement_id}` | Yes | — | `204` |

**`BedCreate`**: `{name: str (1–200 chars, trimmed), notes?: str (max 2000)}`.

**`PlacementCreate`**: `{plant_id: int (>0), x_inches: float (≥0), y_inches: float (≥0), width_inches: float (>0), height_inches: float (>0), shape: "rectangle"|"circle", planted_date: date, notes?: str (max 2000)}`.

Accessing another user's bed returns 404 (not 403) to avoid leaking existence.

**`PlacementResponse`** includes `plant_name` (joined from `plants` table, not a stored column).

### Containers (`/containers`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `POST` | `/containers` | Yes | `ContainerCreate` | `201 ContainerResponse` |
| `GET` | `/containers` | Yes | — | `200 list[ContainerResponse]` |
| `PUT` | `/containers/{container_id}` | Yes | `ContainerUpdate` | `200 ContainerResponse` |
| `DELETE` | `/containers/{container_id}` | Yes | — | `204` |

**`ContainerCreate`**: `{name: str (1–200 chars, trimmed), plant_id?: int (>0), planted_date?: date, shape: "rectangle"|"circle", x_inches: float (≥0), y_inches: float (≥0), width_inches: float (>0), height_inches: float (>0), notes?: str (max 2000)}`. `planted_date` requires `plant_id` — setting a date without a plant returns 422.

**`ContainerUpdate`**: same fields, all optional. `plant_id: null` removes the plant from the container; `planted_date: null` clears the planting date. The same plant/date consistency rule applies after the update is applied.

**`ContainerResponse`** includes `plant_name` (joined from `plants` table, not a stored column; `null` when the container has no plant). Never includes `user_id`.

Containers are freestanding pots/planters — not tied to any Bed. They have their own `x_inches`/`y_inches` position on the whole-garden canvas. Creating or updating a bed or container checks for collisions against every other bed and container the user owns (not just other containers); an overlap returns `409` naming the conflicting entity. If `x_inches`/`y_inches` are omitted on create, a free position is auto-placed instead of defaulting to `(0, 0)`. There is still no bounds check — the canvas itself is unbounded by design.

### Moisture (`/beds/{bed_id}/moisture`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `POST` | `/beds/{bed_id}/moisture` | Yes | `MoistureCreate` | `201 MoistureResponse` |
| `GET` | `/beds/{bed_id}/moisture` | Yes | `?limit=50` (1–500) | `200 list[MoistureResponse]` |
| `GET` | `/beds/{bed_id}/moisture/latest` | Yes | — | `200 MoistureResponse \| null` |

**`MoistureCreate`**: `{moisture_pct: float (0.0–100.0), read_at?: datetime}`. `read_at` must not be more than 5 minutes in the future.

### Rainfall (`/beds/{bed_id}/rainfall`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `POST` | `/beds/{bed_id}/rainfall` | Yes | `RainfallLogCreate` | `201 RainfallLogResponse` |
| `GET` | `/beds/{bed_id}/rainfall` | Yes | `?limit=50` (1–500) | `200 list[RainfallLogResponse]` |

**`RainfallLogCreate`**: `{rainfall_in: float (>=0.0, no upper bound), logged_at?: datetime}`. `logged_at` must not be more than 5 minutes in the future. `source` is not client-supplied — the server always stores `"manual"` (there is no rain-sensor abstraction analogous to `sensors/`; that's reserved for a future automated weather-sourced log with `source="owm"`).

### Fertilizer Logs (`/beds/{bed_id}/placements/{placement_id}/fertilizer-logs`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `POST` | `…/fertilizer-logs` | Yes | `FertilizerLogCreate` | `201 FertilizerLogResponse` |
| `GET` | `…/fertilizer-logs` | Yes | — | `200 list[FertilizerLogResponse]` |
| `DELETE` | `…/fertilizer-logs/{log_id}` | Yes | — | `204` |

**`FertilizerLogCreate`**: `{applied_date: date, product_name: str (1–200, trimmed), quantity?: float (>0), unit?: str (max 20), notes?: str (max 1000)}`.

### Settings (`/settings`)

| Method | Path | Auth | Request body | Response |
|--------|------|------|-------------|----------|
| `GET` | `/settings` | Yes | — | `200 SettingsResponse` |
| `PATCH` | `/settings` | Yes | `SettingsPatchRequest` | `200 SettingsResponse` |

**`SettingsResponse`**: `{username, zone, has_api_key: bool, location: str | null}`. The API key itself is never returned.

**`SettingsPatchRequest`**: All fields optional. `zone` must be a valid USDA zone (3a–11b). `api_key`: `undefined` = leave unchanged; `""` = clear stored key; non-empty = encrypt and store. `location`: `undefined` = leave unchanged; `""` = clear; non-empty = set.

### Weather (`/weather`)

| Method | Path | Auth | Response |
|--------|------|------|----------|
| `GET` | `/weather` | Yes | `200 WeatherResponse` |

**`WeatherResponse`**: `{available: bool, reason: "no_key"|"no_location"|"api_error"|null, location_name: str|null, current: CurrentConditions|null, forecast: ForecastDay[], frost_alert: bool, frost_threshold_f: float, heat_alert: bool, heat_threshold_f: float, cached_at: datetime|null}`.

**`ForecastDay`**: `{date: str, min_f: float, max_f: float, description: str, icon: str, frost_risk: bool, heat_risk: bool, precip_mm: float, pop: float}`. `precip_mm` is the day's actual precipitation in mm (0.0 on dry days); `pop` is OWM's probability of precipitation (0.0–1.0).

`frost_alert` is `true` if `current.temp_f <= frost_threshold_f` OR any of the next 3 forecast days has `frost_risk: true` (`frost_risk` is `min_f < frost_threshold_f`).

`heat_alert` is the mirror image: `true` if `current.temp_f >= heat_threshold_f` OR any of the next 3 forecast days has `heat_risk: true` (`heat_risk` is `max_f >= heat_threshold_f`).

The endpoint never returns an HTTP error for weather failures — it always returns 200 with `available: false` and a `reason`.

### Recommendations (`/recommendations`)

| Method | Path | Auth | Response |
|--------|------|------|----------|
| `GET` | `/recommendations` | Yes | `200 RecommendationsResponse` |

**`RecommendationsResponse`**: `{beds: BedRecommendations[], generated_at: datetime}`.

Each `Recommendation` has `kind` (`"water"|"no_water_rain"|"cover_frost"|"heat_stress"|"fertilize"|"zone_warning"`), `message` (human-readable), and `priority` (`"high"|"medium"|"low"`).

### Dashboard (`/dashboard`)

| Method | Path | Auth | Response |
|--------|------|------|----------|
| `GET` | `/dashboard` | Yes | `200 DashboardResponse` |

`DashboardResponse` is a superset of the recommendations response — it adds `beds: BedSummary[]` where each `BedSummary` includes the latest `MoistureSummary` and the list of `PlacementResponse` objects. Designed to power the main dashboard view with a single HTTP request.

Query strategy: one `selectinload` query for beds + placements + plant names, then two aggregate subqueries for latest moisture and fertilizer, then one weather fetch — total of 4 DB round trips and at most 1 OWM call (cache hit is 0).

---

## 8. Authentication & Authorization

### Registration

`POST /auth/register` validates the request via `RegisterRequest` (Pydantic), checks for a duplicate username (`db.query(User).filter(User.username == body.username).first()`), then calls `hash_password(body.password)` (bcrypt with random salt) and writes the `User` row. The default zone is `"6a"`.

### Login

`POST /auth/login` (`backend/app/routers/auth.py`):

```
1. Look up user by username
   - If not found → dummy_verify(password) → 401 "Invalid credentials."
     (dummy_verify runs bcrypt to equalise timing with the found-user path)

2. Lockout check (BEFORE password verify)
   - If locked_until is set and not expired → 401 "Invalid credentials."
   - If lock has expired → clear failed_login_attempts and locked_until

3. verify_password(password, user.hashed_password)
   - If wrong → increment failed_login_attempts
   - If failed_login_attempts >= 5 → set locked_until = now + 15 min → 401
   - If correct → reset failed_login_attempts = 0, locked_until = None
   - Set httpOnly `access_token` cookie via `create_access_token(user)` and a readable `csrf_token` cookie → return UserResponse
```

All login failures return the identical error message `"Invalid credentials."` regardless of whether the account doesn't exist, the password is wrong, or the account is locked.

### Token

JWTs are HS256-signed with `JWT_SECRET_KEY`. Payload: `{"sub": "<user_id>", "ver": <token_version>, "exp": ..., "iat": ..., "type": "access"}`. Default expiry: 60 minutes.

### Session handling (frontend)

On successful login the server sets two cookies: an httpOnly `access_token` cookie (inaccessible to JavaScript) carrying the signed JWT, and a readable `csrf_token` cookie carrying a random nonce. `apiFetch` (`frontend/src/api/client.ts`) sends every request with `credentials: 'include'` so the browser attaches the `access_token` cookie automatically; it also reads `csrf_token` from `document.cookie` and adds it as an `X-CSRF-Token` header on every request. The backend's `CSRFMiddleware` enforces this header for all mutating requests outside `/auth/`.

Because there is no client-readable token, auth state is established on mount: `App.tsx` fires `GET /auth/me` in a `useEffect` and shows a "Loading…" card until the response arrives. A 200 sets the logged-in user; a 401 renders the login page.

### Route protection

`get_current_user` (`backend/app/dependencies/auth.py`) is a FastAPI `Depends` used on every protected route:
1. Reads the `access_token` cookie from the request — if absent, returns 401 "Not authenticated."
2. Calls `decode_access_token(token)` and extracts `payload["sub"]` (user id) and `payload["ver"]` (token version) — any `JWTError`, `KeyError`, or `ValueError` returns 401 "Invalid or expired token."
3. Fetches `User` by id and checks `user.is_active` — missing or inactive user returns 401.
4. Compares `payload["ver"]` against `user.token_version` — a mismatch (stale token) returns 401; otherwise returns the `User` ORM object.

### Resource ownership

`get_user_bed(bed_id, user, db)` (`backend/app/dependencies/bed.py`) checks `bed.user_id == user.id` and raises 404 (not 403) if the bed doesn't belong to the requesting user. This prevents cross-user resource enumeration.

---

## 9. Security Measures

### Input validation and sanitisation

All external input passes through Pydantic v2 schemas before reaching any router logic:
- String fields have explicit `min_length`, `max_length`, and `Field(...)` constraints
- `username` is validated against `r"[A-Za-z0-9_-]+"` (no spaces, no special chars) (`backend/app/schemas/auth.py:19`)
- `password` is capped at 128 characters on both register and login to prevent DoS via bcrypt with long inputs
- `moisture_pct` is `ge=0.0, le=100.0` (`backend/app/schemas/moisture.py:8`)
- `rainfall_in` is `ge=0.0` (`backend/app/schemas/rainfall.py:8`)
- `x_inches`/`y_inches` are `ge=0.0`; `width_inches`/`height_inches` are `gt=0.0`; `shape` is validated against `{"rectangle", "circle"}`
- `zone` is validated against `VALID_ZONES` (the 18 valid USDA zone strings)
- `api_key` is capped at 256 characters; `location` at 200 characters
- `read_at`/`logged_at` must not be more than 5 minutes in the future

Validation errors return HTTP 422 with the generic body `{"detail": "Invalid request data."}`. The raw Pydantic error (which includes the submitted value in `input`) is stripped before logging (`backend/app/main.py:79`).

### SQL injection protection

All DB access uses SQLAlchemy ORM queries or parameterised `text()` calls with `.bindparams()`. Raw string interpolation into SQL is never used.

### CORS

`CORSMiddleware` is configured with `allow_origins=settings.allowed_origins_list` — a parsed list from the `ALLOWED_ORIGINS` env var. Wildcards are never used. Unknown origins are not reflected. Allowed methods: `GET, POST, PUT, DELETE, PATCH`. Allowed headers: `Authorization, Content-Type, X-CSRF-Token`.

Tests confirm this in `test_security_foundation.py:TestCORS`.

### Security headers (every response)

Applied by `SecurityHeadersMiddleware` on every HTTP response including 500s:

| Header | Value | Purpose |
|--------|-------|---------|
| `X-Frame-Options` | `DENY` | Prevents clickjacking |
| `X-Content-Type-Options` | `nosniff` | Prevents MIME sniffing |
| `Content-Security-Policy` | `default-src 'self'` | Restricts resource loading to same origin |
| `Strict-Transport-Security` | `max-age=63072000; includeSubDomains` | 2-year HSTS; browsers refuse plain HTTP after first visit |
| `Referrer-Policy` | `no-referrer` | No referrer header on cross-origin requests |

The middleware catches unhandled exceptions and returns a generic 500 response *with security headers* (`backend/app/middleware/security_headers.py:49`). This matters because FastAPI's `ServerErrorMiddleware` sits outside the middleware stack and would bypass header injection.

### Error response sanitisation

- All unhandled exceptions return `{"detail": "An internal error occurred."}` — no stack traces, no file paths, no exception messages.
- All JWT errors return `{"detail": "Invalid or expired token."}`.
- All auth failures return `{"detail": "Invalid credentials."}` — locked accounts, wrong passwords, and nonexistent users are indistinguishable.
- `RequestValidationError` returns `{"detail": "Invalid request data."}`.

### Account lockout (brute force protection)

After 5 consecutive failed login attempts, `locked_until` is set to `now + 15 minutes`. Subsequent login attempts (including correct passwords) return 401 until the lock expires. The lock check runs *before* `verify_password`, so the failure counter does not increment while the account is locked (`backend/app/routers/auth.py:65`).

### Timing attack prevention

`dummy_verify(password)` (`backend/app/auth/hashing.py:16`) runs a full bcrypt comparison against `_DUMMY_HASH` (computed once at module load) when the username is not found. This ensures that the "user not found" path takes approximately the same time as the "user found, wrong password" path, preventing username enumeration via response timing.

### Secrets management

| Secret | How stored | How generated |
|--------|-----------|---------------|
| `SECRET_KEY` | `.env` (never in code) | `secrets.token_hex(32)` |
| `JWT_SECRET_KEY` | `.env` (never in code) | `secrets.token_hex(32)` |
| `FIELD_ENCRYPTION_KEY` | `.env` (never in code) | `Fernet.generate_key()` |
| `OPENWEATHER_API_KEY` | `.env` (server-level) | OWM dashboard |
| Per-user OWM keys | `users.encrypted_api_key` (Fernet-encrypted) | Entered by user |

The `.env` file should be `chmod 600` and never committed to version control. The `.gitignore` excludes `.env`. `FIELD_ENCRYPTION_KEY` can be rotated without downtime using `rotate_keys.py` (see [Fernet key rotation](#fernet-key-rotation-1)).

### Fernet field encryption

Per-user OWM API keys are encrypted at rest using `cryptography.fernet.MultiFernet`. The active key is always the first in the comma-separated `FIELD_ENCRYPTION_KEY` list; all listed keys can decrypt (enabling zero-downtime rotation). The plaintext key is never logged or returned in any API response.

### HMAC-SHA256 request signing

`RequestSigner` is used for all outbound OWM HTTP requests (`backend/app/weather/service.py:28`). The signing headers bind the method, timestamp (±60 s window), endpoint path, key ID, and a 16-byte random nonce. Constant-time `hmac.compare_digest` is used for the HMAC comparison. Nonces are stored and replays are rejected. The `require_signed_request(signer)` FastAPI dependency (`backend/app/dependencies/signing.py`) can protect inbound endpoints (e.g. for a future sensor push API).

### TLS enforcement (production)

Two layers:
1. `Settings.validate_production_requirements` (pydantic `model_validator`) raises `ValidationError` at startup if `ENV=production` and either SSL path is empty.
2. `check_production_https(settings)` (`backend/app/startup.py:16`) checks that the cert files actually *exist on disk* before the server accepts connections.

In production, uvicorn is launched with `--ssl-certfile` and `--ssl-keyfile` by the systemd unit.

### Log sanitisation

`_SensitiveDataFilter` (`backend/app/logging_config.py:13`) is applied to both the rotating file handler and the console handler. It redacts any `LogRecord` attribute whose name contains any of `{password, api_key, token, secret, fernet, jwt, key, credential}`. If `record.args` is a dict, keys matching those terms are also redacted.

### Logging configuration

`setup_logging()` sets up:
- A `RotatingFileHandler`: 10 MB max size, 5 backups (sized for SD card use on Pi)
- A `StreamHandler` for console/journal
- Both handlers use `_SensitiveDataFilter`

Security-significant events logged under `garden.security` logger: register, login success/failure, account lockout, zone/location/API key changes, JWT validation failures.

### Production endpoint policy

When `ENV=production`:
- `/docs` (Swagger UI) → `None` (not registered)
- `/redoc` → `None` (not registered)
- `/test-crash` → not registered

### systemd service hardening

`backend/deploy/garden.service` includes:

```ini
PrivateTmp=true          # private /tmp namespace
NoNewPrivileges=true     # process cannot gain new privileges
AmbientCapabilities=CAP_NET_BIND_SERVICE  # bind port 443 as non-root
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
User=garden              # runs as unprivileged garden service account
```

### Dependency vulnerability posture

All Python dependencies are pinned in `requirements.txt` (last pinned 2025-06-17). The recommended update process is one package at a time with test suite validation before merging. Manual vulnerability scanning is available via pip-audit (see [Vulnerability scanning](#vulnerability-scanning-pip-audit) in Section 12) — run periodically and before each deployment. No automated CI-based scanning (e.g. Dependabot) is configured yet.

### HTTP rate limiting

HTTP Rate limiting is applied per-IP via `slowapi`: global default of 120 requests/minute, tightened to 10/minute on `/auth/login` and 5/hour on `/auth/register`. No fail2ban integration.


### Session revocation (token versioning)

Every user has a `token_version` integer (default 0) stored in the database. Each issued JWT embeds the user's current `token_version` as the `ver` claim. On every `POST /auth/logout`, the server increments `token_version` and commits it before clearing the cookies. On every authenticated request, `get_current_user` compares the token's `ver` claim against the stored value; a mismatch returns 401 immediately.

This means logout is effectively "logout everywhere" — all tokens previously issued for that user (including any cached by other clients or devices) are invalidated at once. There is no per-device or per-session granularity; that is intentional for this single-household deployment.

`POST /auth/logout` requires a valid session. A request with no cookie or an already-invalidated token returns 401.

### Known non-hardened areas

- **Nonce store is in-process memory** — cleared on restart. In a multi-process deployment (not currently used — single worker), replay protection would be ineffective.

---

## 10. Testing

**Frontend testing Conventions**
Vitest + React Testing Library, configured in `vite.config.ts` under the `test` key. No global test APIs - import `describe`/`it`/`expect`/`vi` explicity from `vitest`. For components that call and API function inside a click/submit handler (not on mount), mock the relevant `src/api/*.ts` module with `vi.mock()` at the top of the test file. Components that fetch on mount (e.g. `MoistureWidget`) need a different approach - not yet established; decide before testing the first such component, rather than letting each prompt improvise its own parrter. 

**Framework**: `pytest` 9.1.0 with `pytest-asyncio` 1.4.0 (`asyncio_mode = auto`).

**Total collected**: **474 tests** across 14 test files.

**Test database**: Each test file creates its own `create_engine("sqlite:///:memory:", poolclass=StaticPool)` and overrides `get_db` via `app.dependency_overrides`. Tables are created before each test and dropped after via an `autouse` fixture. This gives full isolation without touching the real `garden.db`.

**Test client**: `fastapi.testclient.TestClient` (Starlette/httpx under the hood), created with `raise_server_exceptions=False` so 500 responses are returned as HTTP responses rather than propagated as Python exceptions.

### Test coverage by file

| File | What's covered |
|------|----------------|
| `test_auth.py` | Registration (valid, duplicate, invalid username/password), login (success, wrong password, unknown user), lockout (5 failures, lock blocks correct pwd, counter invariant while locked, lock expiry, counter reset), protected routes (valid/missing/invalid/expired/tampered tokens) |
| `test_security_foundation.py` | All 5 security headers on success/404/500, global exception handler (generic message, no traceback/path leakage), CORS (unknown origin blocked, allowed origin reflected, preflight) |
| `test_signing.py` | `sign()` header structure, `verify()` accept/reject (expired past/future, wrong key, bad timestamp, tampered sig, wrong endpoint, wrong method, different secrets, replay, nonce not consumed on bad sig), anomaly logging, FastAPI dependency integration |
| `test_deployment.py` | Settings validator (production requires both SSL paths), `check_production_https` (missing cert/key/both, files exist, dev/test no-op, error message content), systemd service file assertions (13 assertions on directives), production endpoint policy (docs/redoc/crash absent) |
| `test_rotate_keys.py` | No-op rotation, single key plaintext preservation, old key cannot decrypt new ciphertext, no .tmp file left behind, multiple users, MultiFernet chain, repeated rotation, DB failure rollback (transition state in .env), missing .env/key error exits |
| `test_garden.py` | Bed CRUD, auth on all routes, cross-user isolation (can't read/modify other user's beds), placement CRUD, position conflict (409), cascade delete |
| `test_plants.py` | List all plants, zone filter |
| `test_moisture.py` | Submit reading, list readings with limit, get latest (null/present), input validation (out-of-range moisture_pct, future read_at) |
| `test_rainfall.py` | Submit log, list logs with limit, ownership isolation, cascade delete, input validation (negative rainfall_in, future logged_at) |
| `test_fertilizer_log.py` | Create/list/delete logs, ownership chain (bed → placement → log) |
| `test_recommendations.py` | All five rule functions (watering/frost/heat/fertilizer/zone), precip_mm/pop-aware rain detection, service aggregation |
| `test_dashboard.py` | Dashboard aggregation with beds/moisture/recommendations |
| `test_weather.py` | 401 unauthenticated, available=False for no_location/no_key/api_error, full success response, frost_alert + heat_alert logic, OWM JSON parsing (heat_risk, precip_mm/pop incl. missing-key defaults), cache hit/miss/invalidation, user key priority over server key |
| `test_heat.py` | `heat_threshold_f` per zone tier (3–11), "3a"/"3b" map to same threshold, default on parse failure |
| `test_settings.py` | GET settings, PATCH zone/location/api_key (set/clear), invalid zone rejected |
| `test_models.py` | ORM model field integrity |

### Running tests

```bash
cd backend
source .venv/bin/activate
pytest                    # run all 474 tests
pytest -v                 # verbose output
pytest tests/test_auth.py # single file
pytest -k "lockout"       # by keyword
```

`conftest.py` sets all required env vars (`ENV=test`, `SECRET_KEY`, `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `DATABASE_URL=sqlite:///:memory:`, etc.) before any app module is imported, so no `.env` file is needed to run the test suite.

---

## 11. Local Development Setup

### Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.11+ |
| Node.js | 18+ |
| npm | 9+ |

### 1 — Clone and configure

```bash
git clone <repo-url> garden-dashboard
cd garden-dashboard/backend
cp .env.example .env
```

Generate secrets and fill in all `REPLACE_WITH_*` placeholders in `.env`:

```bash
# SECRET_KEY
python3 -c "import secrets; print(secrets.token_hex(32))"

# JWT_SECRET_KEY (run again — must differ from SECRET_KEY)
python3 -c "import secrets; print(secrets.token_hex(32))"

# FIELD_ENCRYPTION_KEY
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Leave `SSL_CERTFILE` and `SSL_KEYFILE` empty and `ENV=development` for local use.

### 2 — Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The lifespan creates all DB tables and seeds the plant catalog on first start. The SQLite file is `backend/garden.db`.

`requirements-dev.txt` adds pip-audit on top of `requirements.txt` for local vulnerability scanning — it is not installed on the Pi (Section 12 installs only from `requirements.txt`).

### 3 — Frontend

```bash
cd frontend
npm install
npm run dev     # Vite dev server on http://localhost:5173
```

`vite.config.ts` proxies `/api/*` → `http://localhost:8000/*` (stripping the `/api` prefix). Open `http://localhost:5173` in a browser.

### 4 — Running the test suite

```bash
cd backend
source .venv/bin/activate
pytest          # all 474 tests; no .env required
```

### Development vs production behaviour differences

| Behaviour | `ENV=development` | `ENV=production` |
|-----------|------------------|-----------------|
| TLS required | No | Yes (hard startup failure) |
| `/docs` and `/redoc` | Available | Disabled |
| `/test-crash` endpoint | Available | Absent |

---

## 12. Deployment

The intended target is a Raspberry Pi running Raspberry Pi OS Bookworm (64-bit). The backend runs as a systemd service on port 443 with TLS.

### 1 — Prepare the Pi

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git python3 python3-venv python3-pip openssl curl

# Node.js 18+ (one-time frontend build)
curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash -
sudo apt install -y nodejs
```

### 2 — Create service account and install directory

This is a one-time setup. It creates a dedicated system account that owns the running process without a login shell, and gives the `pi` user group-write access so routine updates don't require `sudo`.

```bash
# Dedicated, unprivileged service account — no home directory, no login shell
sudo useradd --system --no-create-home --shell /usr/sbin/nologin garden

# Create the install root, owned by the new account
sudo mkdir -p /opt/garden-dashboard
sudo chown garden:garden /opt/garden-dashboard

# Add pi to the garden group so git pull / npm build work without sudo
sudo usermod -aG garden pi

# Group-writable + setgid so files created here inherit the garden group
sudo chmod 2775 /opt/garden-dashboard

# Log out and back in (or run: newgrp garden) for group membership to take effect
```

### 3 — Clone and install

Because `pi` is now in the `garden` group and the directory is group-writable, the clone runs as `pi` — no `sudo` needed.

```bash
git clone <repo-url> /opt/garden-dashboard
cd /opt/garden-dashboard/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4 — Configure `.env` for production

```bash
cp .env.example .env
# Fill in all values (see below), then lock ownership to the garden account.
# pi created the file, so the chown must happen AFTER it is filled in:
sudo chown garden:garden /opt/garden-dashboard/backend/.env
sudo chmod 600 /opt/garden-dashboard/backend/.env
```

The `chmod 600` keeps the file unreadable to the group even though the rest of the directory is group-writable — this is intentional.

Required production values:

```ini
ENV=production
DATABASE_URL=sqlite:////opt/garden-dashboard/backend/garden.db
SSL_CERTFILE=/etc/garden/fullchain.pem
SSL_KEYFILE=/etc/garden/privkey.pem
ALLOWED_ORIGINS=https://192.168.1.42    # your Pi's LAN IP
LOG_FILE=/opt/garden-dashboard/backend/logs/garden.log
```

### 5 — Generate a TLS certificate

#### Option A — Self-signed (local network, recommended)

```bash
sudo mkdir -p /etc/garden
sudo openssl req -x509 -newkey rsa:4096 -nodes \
  -keyout /etc/garden/privkey.pem \
  -out /etc/garden/fullchain.pem \
  -days 825 \
  -subj "/CN=garden.local" \
  -addext "subjectAltName=IP:192.168.1.42,DNS:garden.local"

sudo chown pi:pi /etc/garden/privkey.pem /etc/garden/fullchain.pem
sudo chmod 600 /etc/garden/privkey.pem
sudo chmod 644 /etc/garden/fullchain.pem
```

To remove browser warnings, install `fullchain.pem` as a trusted CA on each device:
- **macOS**: double-click `.pem` → Keychain Access → Always Trust
- **iOS**: AirDrop → Settings → Profile Downloaded → Install → General → About → Certificate Trust Settings
- **Android**: Settings → Security → Install from storage
- **Windows**: double-click → Install Certificate → Local Machine → Trusted Root Certification Authorities

#### Option B — Let's Encrypt (Pi with public domain)

```bash
sudo apt install -y certbot
sudo certbot certonly --standalone -d yourdomain.example.com
```

Set in `.env`:
```ini
SSL_CERTFILE=/etc/letsencrypt/live/yourdomain.example.com/fullchain.pem
SSL_KEYFILE=/etc/letsencrypt/live/yourdomain.example.com/privkey.pem
```

Auto-renewal hook:
```bash
echo '#!/bin/sh\nsystemctl restart garden' | \
  sudo tee /etc/letsencrypt/renewal-hooks/deploy/restart-garden.sh
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/restart-garden.sh
```

### 6 — Build the frontend

```bash
cd /opt/garden-dashboard/frontend
npm install
npm run build   # outputs to frontend/dist/
```

The backend serves only the JSON API; `frontend/dist/index.html` and assets can be opened directly as `file://` in a browser on the local network, or served by nginx/Caddy as a reverse proxy in front of the uvicorn HTTPS server.

### 7 — Install the systemd service

```bash
sudo cp /opt/garden-dashboard/backend/deploy/garden.service \
        /etc/systemd/system/garden.service

sudo systemctl daemon-reload
sudo systemctl enable garden
sudo systemctl start garden
sudo systemctl status garden
```

The service unit (`backend/deploy/garden.service`) runs uvicorn as the `garden` user with `CAP_NET_BIND_SERVICE` (to bind port 443 without root), `PrivateTmp=true`, and `NoNewPrivileges=true`. Logs go to the systemd journal (`journalctl -u garden -f`) and to the rotating file at `LOG_FILE`.

### 8 — Verify

```bash
curl -k https://192.168.1.42/health
# {"status":"ok"}
```

(`-k` for self-signed certs; use the trusted cert from step 4 in your browser.)

### 9 — Updating

`git pull` and `npm run build` run as `pi` (group write access covers both). Restarting the service always needs `sudo` — that hasn't changed.

```bash
cd /opt/garden-dashboard
git pull
cd backend && source .venv/bin/activate && pip install -r requirements.txt
cd ../frontend && npm install && npm run build
sudo systemctl restart garden
```

### Service management

| Task | Command |
|------|---------|
| View live logs | `journalctl -u garden -f` |
| Recent logs | `journalctl -u garden -n 100` |
| Restart | `sudo systemctl restart garden` |
| Stop | `sudo systemctl stop garden` |
| Disable autostart | `sudo systemctl disable garden` |

### Fernet key rotation

Run when `FIELD_ENCRYPTION_KEY` may have been exposed, `.env` was accidentally committed, or as periodic security hygiene (e.g. every 90 days):

```bash
cd backend
source .venv/bin/activate
python rotate_keys.py
```

The script is safe to re-run if interrupted — the three-phase design guarantees the database is always decryptable:
1. **Transition**: `.env` updated to `NEW,OLD` — app decrypts either key
2. **Re-encrypt**: all `users.encrypted_api_key` rows atomically re-encrypted with `NEW`
3. **Finalise**: `.env` updated to `NEW` only — `OLD` retired

If the DB transaction fails (phase 2), `.env` stays in transition state (`NEW,OLD`) and the database is unchanged. Re-running the script is safe.

If phase 3 (`.env` write) fails, the database is already correct — manually set `FIELD_ENCRYPTION_KEY=<new key>` in `.env` to complete (the new key is printed during the run).

### Dependency updates

Never run `pip install --upgrade` across all packages at once. Update one package at a time:
```bash
pip install --upgrade <package>
pip freeze > requirements.txt  # update the pinned version
pytest                          # verify nothing broke
```

### Vulnerability scanning (pip-audit)

One-time setup on your dev machine (not needed on the Pi):
```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Run periodically and always before deploying:
```bash
pip-audit
```

This audits whatever is installed in your active venv against known CVEs (PyPI Advisory DB + OSV). If something comes back:

- **A fix exists** — follow the one-package-at-a-time upgrade process above, then re-run `pip-audit` to confirm it is clear.
- **No fix exists yet** — suppress the specific finding with `pip-audit --ignore-vuln <VULN-ID>` so it does not keep flagging the same known, unfixable issue. Only do this after confirming there is genuinely no available fix, and note the reason in a comment if the ignore flag ever gets scripted.

### Backup & Restore

`backup_db.py` creates a daily, timestamped, gzip-compressed archive containing:
- A consistent SQLite snapshot created via `VACUUM INTO` — safe while the app is running, no service restart required.
- A copy of `.env` — includes the Fernet encryption key and JWT secret, required for full disaster recovery.

Archives are written to `BACKUP_DIR` (default: `./backups`, set in `.env`) as `garden-backup-YYYYMMDD-HHMMSS.tar.gz`. The 14 most recent are retained; older ones are pruned automatically after each successful run.

**Security note:** because `.env` (encryption + JWT keys) is included for full disaster recovery, wherever `BACKUP_DIR` ends up must be access-controlled the same way you protect `.env` itself. The backup script creates `BACKUP_DIR` with `700` permissions and each archive with `600` permissions automatically.

**Storage note:** the default `BACKUP_DIR` is `./backups` inside the Pi's installation directory — on the same SD card as the live database. This is a safe working default but **does not protect against the SD card itself failing**. For real disaster-recovery protection, set `BACKUP_DIR` in `.env` to a mounted USB drive or network share, or periodically copy the backup folder to a separate machine.

#### Enabling the systemd timer

The timer fires `garden-backup.service` once daily. `Persistent=true` means a missed run (Pi was off) executes at next boot.

```bash
sudo cp backend/deploy/garden-backup.service /etc/systemd/system/
sudo cp backend/deploy/garden-backup.timer   /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable garden-backup.timer
sudo systemctl start garden-backup.timer
```

Check status:
```bash
systemctl list-timers --all | grep garden-backup   # when it last/next ran
journalctl -u garden-backup                         # per-run logs
```

#### Manual backup

```bash
cd backend
source .venv/bin/activate
python backup_db.py
```

#### Restore procedure

1. **Stop the garden service:**
   ```bash
   sudo systemctl stop garden
   ```

2. **Extract the chosen tarball:**
   ```bash
   cd /tmp
   tar -xzf /opt/garden-dashboard/backend/backups/garden-backup-YYYYMMDD-HHMMSS.tar.gz
   ```

3. **Copy the files back into place:**
   ```bash
   cp /tmp/garden.db /opt/garden-dashboard/backend/garden.db
   cp /tmp/.env      /opt/garden-dashboard/backend/.env
   sude chown garden:garden /opt/garden-dashboard/backend/garden.db /opt/garden-dashboard/backend/.env
   chmod 600 /opt/garden-dashboard/backend/.env
   ```

4. **Restart the service:**
   ```bash
   sudo systemctl start garden
   ```

5. **Verify:**
   ```bash
   curl https://<pi-address>/health   # should return {"status":"ok"}
   ```
   Then log in via the browser to confirm the app is working.

---

## 13. Known Limitations & Future Work

### Current limitations

**Limited brute-force mitigation.** Per-IP rate limiting via `slowapi` (10/minute on login, 5/hour on register, 120/minute global default) supplements the account lockout (5 attempts, 15-minute lock). No fail2ban integration.

**Logout invalidates all sessions ("logout everywhere").** The token-version mechanism increments a single counter per user on every logout, which invalidates every outstanding token for that user simultaneously. There is no per-device or per-session revocation — a logout on one device logs out all devices.

**In-process nonce store.** The replay protection nonce store (`RequestSigner._seen_nonces`) lives in memory and is lost on process restart. This is acceptable for the current single-worker, single-process deployment.

**In-process weather cache.** `WeatherCache` is per-process. It does not survive restarts. With a single uvicorn worker this is fine, but it would not work in a multi-worker deployment.

**SQLite only.** The design assumes a single writer (one uvicorn worker). SQLite's write locking would cause contention under concurrent writes. This is appropriate for a home Pi but not for multi-user scale-out.

**Backups are local-only by default.** `backup_db.py` writes archives to `BACKUP_DIR` (default: `./backups`) on the Pi's SD card. This does not protect against the SD card itself failing. Point `BACKUP_DIR` at a mounted USB drive or network share, or periodically copy the backup folder to another machine, for true disaster-recovery protection.

**No CI/CD pipeline.** There is no GitHub Actions (or equivalent) workflow configured. Tests must be run manually.

**No frontend tests.** The React components have no automated tests. The API layer (`frontend/src/api/`) is not tested.

**Sensor support is manual only.** The `MoistureSensor` ABC is in place but only `ManualSensor` is implemented. Integrating a hardware sensor (e.g. Xiaomi Mi Flora BLE) requires implementing the ABC and calling `set_sensor()` at startup.

**OWM One Call 3.0 requires a paid subscription.** The free OWM tier does not include One Call 3.0. Users need a paid OWM subscription for weather features to work.

### Potential future work

- Sensor hardware integration (BLE polling loop, background task)
- Frontend test suite (Vitest + React Testing Library)
- GitHub Actions CI (run `pytest` on push/PR)
- Alembic migrations for any future schema additions (rather than `create_all` for new tables)
- Multi-user household support with shared beds (currently each user's beds are fully isolated)
- Push notifications for high-priority recommendations (e.g. frost alert)
