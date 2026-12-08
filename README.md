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
14. [License](#14-license)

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

    subgraph "Raspberry Pi"
        CADDY["Caddy (port 443)\nHTTPS with Tailscale cert\nserves frontend/dist"]
        UV["uvicorn on 127.0.0.1:8000\n(ASGI server, plain HTTP)"]
        MW["SecurityHeadersMiddleware\n(ASGI, wraps everything)"]
        CORS["CORSMiddleware\n(origin allowlist)"]
        RL["SlowAPIMiddleware\n(per-IP rate limits)"]
        CSRF["CSRFMiddleware\n(X-CSRF-Token vs cookie)"]
        API["FastAPI app\n(routers, Depends, Pydantic)"]
        DB["SQLite\n(garden.db)"]
        CACHE["WeatherCache\n(in-process, 1 h TTL)"]
    end

    subgraph "External"
        OWM["OpenWeatherMap\nOne Call 3.0 + Geocoding"]
    end

    FE -->|"HTTPS /api/*\ncookie + CSRF header"| CADDY
    CADDY -->|"HTTP, /api prefix removed\nX-Forwarded-For"| UV
    UV --> MW
    MW --> CORS
    CORS --> RL
    RL --> CSRF
    CSRF --> API
    API -->|"SQLAlchemy ORM"| DB
    API -->|"cache miss"| CACHE
    CACHE -->|"httpx + HMAC headers"| OWM
    OWM -->|"JSON"| CACHE
    CACHE -->|"WeatherResponse"| API
    API -->|"JSON response"| FE
```

### Request lifecycle

1. The browser sends a request to `https://garden.TAILNET.ts.net/api/<path>`. Caddy terminates HTTPS and forwards it to uvicorn on `127.0.0.1:8000` as `/<path>` (prefix removed), adding `X-Forwarded-For`; uvicorn takes the client address from that header because the request comes from `127.0.0.1` (see [Deployment](#12-deployment)). The httpOnly `access_token` cookie is sent automatically by the browser. For mutating requests (POST/PUT/PATCH/DELETE outside `/auth/`), the frontend also attaches an `X-CSRF-Token` header carrying the value read from the readable `csrf_token` cookie.
2. uvicorn hands the ASGI scope to `SecurityHeadersMiddleware`, which intercepts the `http.response.start` message on the way back out to inject security headers on *every* response (including 500s that bypass FastAPI's exception handlers).
3. `CORSMiddleware` checks the `Origin` header against `settings.allowed_origins_list` and either adds CORS headers or blocks the request.
4. `SlowAPIMiddleware` applies the per-IP rate limit (120/minute default; tighter on the auth routes), returning a generic 429 if exceeded.
5. `CSRFMiddleware` — for mutating methods on paths outside `/auth/` that carry an `access_token` cookie — requires the `X-CSRF-Token` header to match the `csrf_token` cookie, returning 403 on mismatch.
6. FastAPI routes the request to the matching router. Almost every route has `Depends(get_current_user)`, which reads the httpOnly `access_token` cookie, decodes and verifies the JWT (signature, expiry, and token version), and fetches the `User` row from SQLite.
7. The route handler runs its business logic, calling SQLAlchemy for DB operations and the weather service when needed.
8. Pydantic serialises the response, and the middleware injects security headers before bytes hit the wire.

### Why this structure

- **Single-process, single-worker** — appropriate for a home Pi serving 1–5 users; no need for a Redis cache, message queue, or load balancer.
- **SQLite** — zero administration, survives Pi reboots cleanly. The FK pragma is enabled per-connection via a SQLAlchemy event listener (`_set_sqlite_pragma` in `backend/app/database.py`).
- **Frontend served separately** — the frontend is a static build (`frontend/dist/`) that must be served by a web server from the root of its origin, with requests to `/api/*` forwarded to the backend with the `/api` prefix removed. In production Caddy does this (`backend/deploy/Caddyfile`); in development, Vite's dev server proxies `/api` to uvicorn on port 8000 (`server.proxy` in `frontend/vite.config.ts`).
- **Hash-based routing** — the SPA uses `react-router-dom` with `HashRouter` (mounted in `main.tsx`). Routes in `App.tsx`: `/` (Dashboard), `/garden`, `/garden-map`, `/settings`; any other path redirects to `/`. URLs look like `/#/garden`, so reload and the browser's back/forward buttons work. Auth gating still lives in `App.tsx`: while `GET /auth/me` is pending it shows "Loading…", and when logged out it shows the login/register screens (which are not routes) whatever the URL. After login the app always lands on the dashboard; returning to the previously requested page is a possible future improvement. `HashRouter` was chosen because the path after `#` never reaches the server, so the web server needs no "serve `index.html` for unknown paths" rule; `BrowserRouter` would give cleaner URLs but needs that rule.

---

## 3. Tech Stack

### Backend

| Package | Version | Role in this project |
|---------|---------|----------------------|
| **Python** | 3.14 (venv) | Runtime; 3.11+ required (Raspberry Pi OS Bookworm ships 3.11) |
| **FastAPI** | 0.137.1 | HTTP routing, dependency injection, OpenAPI schema generation |
| **uvicorn[standard]** | 0.49.0 | ASGI server; in production plain HTTP on `127.0.0.1:8000` behind Caddy, with `--proxy-headers` |
| **SQLAlchemy** | 2.0.51 | ORM, query builder, connection pooling; used in the new 2.0 `mapped_column` style |
| **Alembic** | 1.18.4 | Schema migrations; `render_as_batch=True` for SQLite ALTER TABLE compatibility |
| **Pydantic** | 2.13.4 | Request/response validation and serialisation; v2 `field_validator`/`model_validator` |
| **pydantic-settings** | 2.14.2 | Loads `.env` into typed `Settings` object with startup validation |
| **python-dotenv** | 1.2.2 | `.env` parsing in `rotate_keys.py`; also used by pydantic-settings to read `.env`. The Alembic migration env does not use it directly: `migrations/env.py` reads `DATABASE_URL` from `Settings` |
| **bcrypt** | 5.0.0 | Password hashing; `gensalt()` generates a fresh salt per hash |
| **PyJWT** | 2.15.1 | JWT encode/decode. `JWT_ALGORITHM` may be HS256, HS384 or HS512 (validated at startup; default HS256); the algorithm is never taken from the token; `decode_access_token` raises `JWTError` (PyJWT's `PyJWTError`) on expiry |
| **cryptography** | 50.0.0 | Provides `Fernet` (AES-128-CBC + HMAC-SHA256) for at-rest API key encryption |
| **slowapi** | 0.1.10 | Per-IP HTTP rate limiting (`Limiter` + `SlowAPIMiddleware`); no-op when `ENV=test` |
| **httpx** | 0.28.1 | Async HTTP client for OpenWeatherMap calls; also the test client via Starlette |
| **pytest** | 9.1.0 | Test runner (in `requirements-dev.txt`, not `requirements.txt`) |
| **pytest-asyncio** | 1.4.0 | `asyncio_mode = auto` — all `async def` tests run under asyncio (in `requirements-dev.txt`, not `requirements.txt`) |

### Frontend

| Package | Version | Role |
|---------|---------|------|
| **React** | 19.2.6 | UI; `StrictMode` enabled |
| **TypeScript** | 6.0.2 | Static typing throughout |
| **Vite** | 8.0.12 | Dev server with `/api` proxy; production `tsc -b && vite build` |
| **@vitejs/plugin-react** | 6.0.1 | Babel-based React fast refresh |
| **react-router-dom** | 7.18.7 | Client-side routing (`HashRouter`, `Routes`, `useNavigate`) |
| **interactjs** | 1.10.27 | Drag/resize gestures on the SVG canvases (`BedCard.tsx`, `GardenMapPage.tsx`), through the shared `useMoveGesture` (drag-to-move) and `useResizeGesture` (corner resize) hooks |
| **@fontsource/manrope** | 5.3.2 | Self-hosted Manrope (latin 400/600/800), imported in `main.tsx` and bundled by Vite; the app makes no external font requests |
| **vitest** | 4.1.9 | Test runner; config lives under the `test` key in `vite.config.ts` |
| **jsdom** | 29.1.1 | DOM environment for Vitest (`environment: 'jsdom'`) |
| **@testing-library/react** | 16.3.2 | Component rendering and queries in tests |
| **@testing-library/jest-dom** | 6.9.1 | Extra DOM matchers; registered in `src/test/setup.ts` |
| **@testing-library/user-event** | 14.6.1 | Simulates real user interactions (typing, clicking) in tests |
| **@playwright/test** | 1.65.2 | End-to-end smoke tests in a real Chromium (`e2e/`, `playwright.config.ts`) |
| **eslint** | 10.3.0 | Linting |
| **typescript-eslint** | 8.59.2 | TypeScript parser/rules for ESLint |
| **eslint-plugin-react-hooks** | 7.1.1 | Hook rules (deps, ordering, immutability) |
| **eslint-plugin-react-refresh** | 0.5.2 | Fast-refresh safety rules |

**Tooling.** `.nvmrc` (Node 24) and `.python-version` (Python 3.11, the Pi target) at the repo root pin the versions CI uses; `nvm use` and pyenv/uv read them locally.

No state management library (Zustand, Redux, etc.) is used. Each page component manages its own state. A small shared hook, `src/hooks/useAsync.ts`, handles load-on-mount data fetching (loading/error/data, `refetch()`, and dropping results from superseded or unmounted requests); `DashboardPage`, `SettingsPage`, `WeatherWidget` and `MoistureWidget` use it, while `GardenPage`, `GardenMapPage` and `FertilizerLogPanel` still fetch by hand (see §5, Frontend architecture).

---

## 4. Directory Structure

`__init__.py` package markers and build/venv output (`node_modules/`, `.venv/`, `dist/`, `__pycache__/`) are omitted for readability.

```
garden-dashboard/
├── README.md
├── LICENSE                          # MIT license
├── .gitignore
├── .nvmrc                           # Node major version (24) for nvm and CI
├── .python-version                  # Python version (3.11, the Pi target) for pyenv/uv and CI
├── .github/
│   ├── workflows/ci.yml             # CI: backend, frontend, e2e and audit jobs (see Section 10)
│   └── dependabot.yml               # Weekly pip / npm / GitHub Actions updates, minor+patch grouped
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory: middleware, routers, lifespan
│   │   ├── config.py                # pydantic-settings Settings class; validates keys at import
│   │   ├── database.py              # SQLAlchemy engine, FK pragma, SessionLocal, get_db()
│   │   ├── db_init.py               # Startup: create + stamp a new DB at head; never migrates an existing one
│   │   ├── startup.py               # Pre-flight TLS file existence check (production guard)
│   │   ├── signing.py               # HMAC-SHA256 RequestSigner (sign + verify + nonce store)
│   │   ├── logging_config.py        # Rotating file + console handlers; _SensitiveDataFilter
│   │   ├── rate_limiting.py         # slowapi Limiter + rate_limit() decorator (no-op in test)
│   │   ├── geometry.py              # Pure overlap/bounds helpers (floats + shape strings → bool)
│   │   ├── canvas_collision.py      # Bed/container collision check + free-position suggestion
│   │   │
│   │   ├── auth/
│   │   │   ├── hashing.py           # bcrypt hash/verify/dummy_verify (timing attack defence)
│   │   │   └── jwt_utils.py         # create_access_token / decode_access_token (PyJWT)
│   │   │
│   │   ├── middleware/
│   │   │   ├── csrf.py              # Pure ASGI CSRF check: X-CSRF-Token vs cookie; /auth/ exempt
│   │   │   └── security_headers.py  # Pure ASGI middleware; injects headers + catches 500s
│   │   │
│   │   ├── dependencies/
│   │   │   ├── auth.py              # get_current_user (JWT → DB → User)
│   │   │   ├── bed.py               # get_user_bed (ownership check → 404 if not owner)
│   │   │   ├── container.py         # get_user_container (ownership check → 404 if not owner)
│   │   │   └── signing.py           # require_signed_request(signer) FastAPI dependency factory
│   │   │
│   │   ├── models/
│   │   │   ├── user.py              # User ORM model
│   │   │   ├── bed.py               # Bed ORM model
│   │   │   ├── plant.py             # Plant ORM model (seed catalog)
│   │   │   ├── plant_placement.py   # PlantPlacement ORM model (CAD inches position)
│   │   │   ├── moisture_reading.py  # MoistureReading ORM model
│   │   │   ├── rainfall_log.py      # RainfallLog ORM model
│   │   │   ├── fertilizer_log.py    # FertilizerLog ORM model
│   │   │   └── container.py         # Container ORM model (freestanding pot/planter)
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
│   │   │   ├── dashboard.py         # DashboardResponse, BedSummary, MoistureSummary
│   │   │   └── container.py         # ContainerCreate, ContainerUpdate, ContainerResponse
│   │   │
│   │   ├── routers/
│   │   │   ├── auth.py              # POST /auth/register, /auth/login, /auth/logout; GET /auth/me
│   │   │   ├── garden.py            # CRUD for /beds and /beds/{id}/placements
│   │   │   ├── plants.py            # GET /plants, GET /plants/{id}
│   │   │   ├── moisture.py          # POST/GET /beds/{id}/moisture, GET /beds/{id}/moisture/latest
│   │   │   ├── rainfall.py          # POST/GET /beds/{id}/rainfall
│   │   │   ├── fertilizer_log.py    # POST/GET/DELETE /beds/{bed}/placements/{p}/fertilizer-logs
│   │   │   ├── weather.py           # GET /weather
│   │   │   ├── recommendations.py   # GET /recommendations
│   │   │   ├── settings.py          # GET/PATCH /settings
│   │   │   ├── dashboard.py         # GET /dashboard (single aggregated response)
│   │   │   └── containers.py        # CRUD for /containers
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
│   │   ├── README                   # Alembic's generated single-database usage note
│   │   ├── script.py.mako           # Migration template
│   │   └── versions/                # Listed in migration order (see Section 6)
│   │       ├── 19aacb750444_initial_schema.py                      # Adds moisture_readings.source
│   │       ├── a1e374062d82_add_user_location.py                   # Adds users.location
│   │       ├── 694107b5b327_add_plant_frost_sensitive.py           # Adds plants.frost_sensitive + backfill
│   │       ├── 05bf360c2f26_add_token_version_to_users.py          # Adds users.token_version
│   │       ├── d6a60869882b_add_containers_table.py                # Creates containers table
│   │       ├── 783b7eac7150_migrate_beds_placements_to_inches_coords.py  # grid_row/col → inches coords
│   │       ├── 4db54b5f92e1_add_heat_sensitive_to_plants_and_.py    # Adds plants.heat_sensitive + rainfall_logs
│   │       └── 431e375d40c7_backfill_plant_heat_sensitive.py       # Data-only heat_sensitive backfill
│   │
│   ├── tests/
│   │   ├── conftest.py              # Sets ENV/SECRET_KEY/JWT_SECRET_KEY/etc before any import
│   │   ├── test_auth.py             # Register, login, lockout, protected routes
│   │   ├── test_security_foundation.py  # Security headers, CORS, global error handler
│   │   ├── test_signing.py          # sign, verify, replay, FastAPI dependency
│   │   ├── test_deployment.py       # Settings validation, startup check, systemd unit and Caddyfile assertions
│   │   ├── test_proxy_tls.py        # TLS_TERMINATED_BY_PROXY config matrix; production app behind a proxy
│   │   ├── test_rotate_keys.py      # Key rotation: no-op, single, multi, MultiFernet, errors
│   │   ├── test_backup.py           # backup_db.py: archive contents, integrity, pruning, permissions
│   │   ├── test_migrations.py       # Fresh DB stamped at head; upgrade from the previous revision; one head
│   │   ├── test_garden.py           # Bed/placement CRUD, auth, cross-user isolation
│   │   ├── test_plants.py           # Plant catalog listing and zone filtering
│   │   ├── test_moisture.py         # Moisture submit, list, latest; input validation
│   │   ├── test_rainfall.py         # Rainfall submit, list, ownership, validation
│   │   ├── test_fertilizer_log.py   # Fertilizer log CRUD and ownership
│   │   ├── test_recommendations.py  # Recommendation engine rules and service
│   │   ├── test_dashboard.py        # Dashboard aggregation
│   │   ├── test_weather.py          # OWM integration, cache, frost/heat, key priority
│   │   ├── test_heat.py             # Zone-number → heat stress alert threshold lookup
│   │   ├── test_settings.py         # Settings read/patch, zone/location/api_key
│   │   ├── test_models.py           # ORM model integrity checks
│   │   ├── test_container.py        # Container ORM model: constraints, FKs, cascades
│   │   ├── test_containers.py       # /containers API CRUD and ownership
│   │   ├── test_geometry.py         # Pure geometry helpers (rect/circle overlap, bounds)
│   │   ├── test_canvas_collision.py # Bed/container collision on create + update, cross-user
│   │   ├── test_rate_limiting.py    # Login/register/global limits, CORS on 429
│   │   ├── test_config_jwt_algorithm.py  # JWT_ALGORITHM validation: only HS256/HS384/HS512 accepted
│   │   ├── test_jwt_characterization.py  # Pins JWT create/decode/get_current_user behavior (hand-built tokens)
│   │   └── test_logging.py          # httpx/httpcore loggers stay at WARNING (no API key in logged URLs)
│   │
│   ├── deploy/
│   │   ├── Caddyfile                # Caddy site: HTTPS (Tailscale cert), dist/ + /api/* → 127.0.0.1:8000
│   │   ├── garden.service           # systemd unit file for the app (uvicorn on 127.0.0.1:8000, hardening)
│   │   ├── garden-backup.service    # systemd oneshot unit that runs backup_db.py
│   │   └── garden-backup.timer      # Daily timer for garden-backup.service (Persistent=true)
│   ├── backup_db.py                 # VACUUM INTO snapshot + .env → gzip archive; prunes to 14
│   ├── rotate_keys.py               # Three-phase Fernet key rotation CLI
│   ├── requirements.txt             # Pinned Python dependencies
│   ├── requirements-dev.txt         # Dev-only: pytest, pytest-asyncio and pip-audit; includes requirements.txt via -r
│   ├── alembic.ini                  # Alembic config (DATABASE_URL loaded dynamically)
│   ├── pytest.ini                   # testpaths=tests, asyncio_mode=auto
│   ├── .env.example                 # Template for .env; all vars documented inline
│   └── garden.db                    # SQLite database (gitignored; created on first run)
│
└── frontend/
    ├── src/
    │   ├── main.tsx                 # React StrictMode root mount, wrapped in HashRouter
    │   ├── App.tsx                  # Root component: auth gate (getMe, login/register) + <Routes>: the four pages nested under the AppShell layout route
    │   ├── App.test.tsx             # Routing + auth gating under MemoryRouter; pages stubbed, api/auth mocked
    │   ├── App.css                  # All application styles (single stylesheet; colors/sizes come from tokens)
    │   ├── index.css                # CSS reset / base element styles
    │   ├── styles/
    │   │   └── tokens.css           # Design tokens ("Night soil"): the only place colors, radii, spacing, type scale are defined
    │   ├── api/
    │   │   ├── client.ts            # apiFetch(): credentials:'include' + X-CSRF-Token header
    │   │   ├── auth.ts              # login(), register(), logout(), getMe()
    │   │   ├── garden.ts            # beds + placements + plant catalog
    │   │   ├── containers.ts        # listContainers(), create/update/deleteContainer()
    │   │   ├── moisture.ts          # submitReading(), listReadings(), getLatestReading()
    │   │   ├── rainfall.ts          # submitRainfall(), listRainfall()
    │   │   ├── fertilizer.ts        # listFertilizerLogs(), createFertilizerLog(), deleteFertilizerLog()
    │   │   ├── settings.ts          # getSettings(), patchSettings()
    │   │   ├── weather.ts           # getWeather()
    │   │   └── dashboard.ts         # getDashboard()
    │   ├── lib/
    │   │   ├── geometry.ts          # Shared overlap/bounds/resize-corner math for both canvases
    │   │   ├── editBox.ts           # Staged edit box: raw-string fields, parseEditBox() parser, editReducer()
    │   │   ├── editBox.test.ts      # Vitest unit tests for the parser and reducer (deep-frozen state)
    │   │   ├── geometry.test.ts     # Vitest unit tests for the geometry helpers
    │   │   ├── resize.ts            # Corner-resize constants + pointer-delta → box math shared by both canvases
    │   │   ├── resize.test.ts       # Vitest unit tests for the resize helpers (hand-computed boxes)
    │   │   ├── dates.ts             # todayISO(), fmtRelative(), fmtMonthDay(), fmtMonthDayYear()
    │   │   ├── dates.test.ts        # Vitest unit tests for the date helpers (fake timers)
    │   │   ├── moisture.ts          # moistureLevel() thresholds + LEVEL_LABELS
    │   │   └── moisture.test.ts     # Vitest unit tests for the moisture helpers
    │   ├── hooks/
    │   │   ├── useAsync.ts          # useAsync(load, deps) → { data, loading, error, refetch }
    │   │   ├── useAsync.test.ts     # renderHook tests: loading/data/error, refetch, races, StrictMode
    │   │   ├── useMoveGesture.ts    # Drag-to-move (interact.js) for keyed nodes, shared by both canvases
    │   │   ├── useMoveGesture.test.tsx    # Fake interact.js: attach/unset per key list, delta math, snap, onEnd
    │   │   ├── useResizeGesture.ts  # Four-corner drag-to-resize (interact.js), shared by both canvases
    │   │   └── useResizeGesture.test.tsx  # Fake interact.js: attach/unset per activeKey, delta math, isAllowed blocking
    │   ├── components/
    │   │   ├── AppShell.tsx         # Layout route: shared header (title, Sign out) + the single <nav> (bottom tab bar on phones, top nav on wide screens) + <main>/<Outlet>
    │   │   ├── LeafIcon.tsx         # The app's leaf mark: 20px inline SVG, aria-hidden (same path as the Garden tab icon)
    │   │   ├── LoginPage.tsx        # Username/password form (restyled)
    │   │   ├── RegisterPage.tsx     # Registration form (restyled)
    │   │   ├── DashboardPage.tsx    # "Today" screen: to-do list built from recommendations, weather, rainfall, soil moisture
    │   │   ├── GardenPage.tsx       # Bed list + per-bed placement editor
    │   │   ├── GardenMapPage.tsx    # Whole-garden map: state, effects and handlers for placing/dragging/resizing beds + containers
    │   │   ├── map/                 # GardenMapPage's presentational pieces (props in, JSX out; no state or effects)
    │   │   │   ├── MapCanvas.tsx          # The <svg>: background, beds, containers, resize handles
    │   │   │   ├── BedEditPanel.tsx       # "Edit {bed}" panel
    │   │   │   ├── ContainerEditPanel.tsx # "Edit {container}" panel (name, shape, plant, planted date)
    │   │   │   ├── DimensionFields.tsx    # X / Y / Width / Height inputs shared by both edit panels
    │   │   │   ├── AddFlowPanel.tsx       # "At x", y"" panel with the bed/container chooser; hosts a form as children
    │   │   │   ├── AddBedForm.tsx         # New-bed form
    │   │   │   ├── AddContainerForm.tsx   # New-container form
    │   │   │   └── __tests__/             # BedEditPanel, ContainerEditPanel, AddForms (AddFlowPanel + both forms)
    │   │   ├── BedCard.tsx          # Per-bed canvas: state, effects and handlers for adding/dragging/resizing/removing plants
    │   │   ├── bed/                 # BedCard's presentational pieces (props in, JSX out; no state or effects)
    │   │   │   ├── BedHeader.tsx          # Bed name (click to rename) + Delete bed
    │   │   │   ├── BedCanvas.tsx          # The <svg>: background, placements, resize handles
    │   │   │   ├── PlacementEditPanel.tsx # "Edit {plant}" panel
    │   │   │   ├── AddPlantPanel.tsx      # "Add plant" panel
    │   │   │   └── __tests__/             # PlacementEditPanel, AddPlantPanel
    │   │   ├── SettingsPage.tsx     # Loads settings (useAsync); failure shows only the error, no form (restyled)
    │   │   ├── SettingsForm.tsx     # Zone, location, OWM API key form, seeded from the loaded settings
    │   │   ├── WeatherWidget.tsx    # Current conditions, frost/heat alerts, 7-day forecast strip
    │   │   ├── MoistureWidget.tsx   # Latest moisture reading + inline log form for a bed
    │   │   ├── RainfallLogForm.tsx  # Per-bed rainfall logging form (inches + optional date/time)
    │   │   ├── FertilizerLogPanel.tsx  # Fertilizer log list + add form
    │   │   └── __tests__/
    │   │       ├── AppShell.test.tsx      # One main nav with four links, current-link marking, navigation, Sign out, child route in <main>, absent on login
    │   │       ├── LoginPage.test.tsx     # Vitest + RTL; mocks api/auth login()
    │   │       ├── RegisterPage.test.tsx  # Vitest + RTL; mocks api/auth register()
    │   │       ├── RainfallLogForm.test.tsx  # Validation, submit/onLogged, pending state; mocks api/rainfall
    │   │       ├── MoistureWidget.test.tsx   # Fetch-on-mount pattern: loading → reading, log + errors, load race; mocks api/moisture
    │   │       ├── DashboardPage.test.tsx    # Loading/failure gates, refetch after rainfall/moisture logs, refresh note, refresh race, Today layout
    │   │       ├── SettingsPage.test.tsx     # Load → form values, save payload/success/failure, no form after a failed load
    │   │       ├── GardenPage.test.tsx       # Bed cards from the load, add-bed failure, error-only render after a failed load
    │   │       ├── GardenMapPage.test.tsx    # Characterization: edit/save/delete/add/move/resize flows; fake interact.js
    │   │       ├── BedCard.flows.test.tsx    # Characterization: edit/save/move/resize/remove/add/rename flows; fake interact.js
    │   │       └── BedCard.resizeHandles.test.tsx  # Regression: handles re-attach after Width/Height is cleared and retyped
    │   ├── test/
    │   │   └── setup.ts             # Vitest setup: jest-dom matchers + RTL cleanup
    ├── public/                      # favicon.svg (served as-is)
    ├── index.html                   # Vite entry point
    ├── e2e/                         # Playwright smoke suite (npm run e2e); not collected by Vitest
    │   ├── global-setup.ts          # Throwaway backend + temp DB, Vite on :5174, register/login once
    │   ├── env.ts                   # Ports, paths, storage-state location
    │   ├── helpers/api.ts           # Create beds/plants through the API (with X-CSRF-Token)
    │   └── *.spec.ts                # today, map-drag, moisture
    ├── playwright.config.ts         # Chromium, 390x844, trace on first retry, artifacts on failure
    ├── vite.config.ts               # /api proxy → API_PROXY_TARGET or http://localhost:8000; Vitest `test` config
    ├── eslint.config.js             # Flat config: js, typescript-eslint, react-hooks, react-refresh
    ├── tsconfig.json                # Project references root
    ├── tsconfig.app.json            # App compiler options (src/)
    ├── tsconfig.node.json           # Compiler options for vite.config.ts, playwright.config.ts and e2e/
    ├── .env.example                 # Documents API_PROXY_TARGET (dev proxy target; default http://localhost:8000; also set by the e2e suite)
    ├── README.md                    # Vite template readme (not project documentation)
    ├── package.json                 # React 19, TypeScript 6, Vite 8, Vitest 4
    └── dist/                        # Production build output (gitignored)
```

---

## 5. Core Components

### `app/main.py` — Application factory

Defines the FastAPI app with a lifespan context manager that:
1. Calls `setup_logging()` (rotating file + console, with sensitive-field filter)
2. Calls `check_production_https(settings)` — raises `RuntimeError` if production and cert files are missing (skipped when `TLS_TERMINATED_BY_PROXY=true`)
3. Prepares the database via `init_database(engine)` (`app/db_init.py`): on a database with no app tables it creates the schema with `Base.metadata.create_all()` and records the head migration revision in `alembic_version`; it never migrates an existing database, and it raises (so the app does not start) if an existing database records a revision other than head (see [Schema evolution](#schema-evolution-alembic-migrations))
4. Seeds the plant catalog via `seed_plants(db)`

Middleware execution order on an inbound request (outermost first). Registration order in `main.py` is the reverse, since the first-added middleware ends up innermost:

```
SecurityHeadersMiddleware → CORSMiddleware → SlowAPIMiddleware → CSRFMiddleware → route handler
```

`CSRFMiddleware` is deliberately innermost so that its 403 responses still pass back out through `CORSMiddleware` and `SecurityHeadersMiddleware`, and therefore carry the correct cross-origin and security headers.

`app.state.limiter` is set to the shared `slowapi` `Limiter` from `app/rate_limiting.py`, and a `RateLimitExceeded` exception handler returns a generic 429 `{"detail": "Too many requests. Please try again later."}` while logging the client IP under `garden.security`. The handler is deliberately sync (not `async`) so `SlowAPIMiddleware` can invoke it directly.

The `RequestValidationError` handler strips the Pydantic `input` field (which contains the raw submitted value) before logging, so passwords and API keys never appear in logs. It returns the generic string `"Invalid request data."` to the client.

In production (`ENV=production`): `/docs`, `/redoc`, and `/test-crash` are all absent.

### `app/config.py` — Settings

`Settings(BaseSettings)` loads from `.env` and validates at startup:
- `SECRET_KEY` and `JWT_SECRET_KEY` must be ≥ 32 characters.
- `FIELD_ENCRYPTION_KEY` must be one or more valid Fernet keys (comma-separated for rotation). The `fernet` property returns a `MultiFernet` so the first key encrypts new data and all keys can decrypt.
- When `ENV=production`, `SSL_CERTFILE` and `SSL_KEYFILE` must both be non-empty unless `TLS_TERMINATED_BY_PROXY` is true (enforced by `model_validator`).
- `allowed_origins_list` parses the comma-separated `ALLOWED_ORIGINS` string into a list.

The module-level singleton `settings = Settings()` is imported everywhere. If any validation fails the process exits before FastAPI starts serving.

### `app/database.py` — Database session

- A SQLAlchemy `event.listens_for(Engine, "connect")` listener runs `PRAGMA foreign_keys=ON` on every new SQLite connection, enabling FK enforcement that SQLite turns off by default.
- `get_db()` is a FastAPI dependency that yields a `SessionLocal` and closes it in the `finally` block.

### `app/auth/hashing.py` — Password security

`hash_password` calls `bcrypt.hashpw` with a fresh `gensalt()` per hash. `dummy_verify` runs a bcrypt comparison against a module-level dummy hash `_DUMMY_HASH` and is called on the unknown-username login path to normalise response timing and prevent enumeration.

### `app/auth/jwt_utils.py` — JWT

Tokens contain `sub` (user ID as string), `ver` (the user's `token_version`), `exp`, `iat`, and `type: "access"`; `exp`, `sub` and `ver` are required on decode. Only HMAC algorithms are used: HS256 by default, HS384 or HS512 if `JWT_ALGORITHM` is set (validated at startup); the algorithm is never taken from the token. Expiry defaults to 60 minutes. `decode_access_token` (PyJWT) raises `JWTError` (an alias of `jwt.PyJWTError`) on invalid signature or expiry; the caller (`dependencies/auth.py`) catches it and raises HTTP 401.

### `app/middleware/security_headers.py` — Security headers

A pure ASGI class (not a Starlette middleware subclass) that intercepts the `http.response.start` message and mutates its headers. It also wraps the inner app in a `try/except Exception` to catch unhandled exceptions that would otherwise bypass header injection via `ServerErrorMiddleware`.

### `app/middleware/csrf.py` — CSRF protection

Also a pure ASGI class. For any request whose method is in `{POST, PUT, PATCH, DELETE}` *and* which carries an `access_token` cookie, the `X-CSRF-Token` header must exactly match the `csrf_token` cookie value; a mismatch or missing header returns 403. Paths starting with `/auth/` are exempt — login, register, and logout have no established session to protect. Requests with no `access_token` cookie are passed through untouched (they will be rejected later by `get_current_user` instead).

### `app/rate_limiting.py` — Rate limiting

Exposes a module-level `slowapi` `Limiter` keyed by `get_remote_address`, with a default limit of `120/minute` — except when `ENV=test`, where the default list is empty. The `rate_limit(limit_string)` decorator applies a per-route limit normally and becomes a no-op pass-through in test mode, so the suite can hammer endpoints without tripping limits. Per-route limits in use: `10/minute` on `/auth/login`, `5/hour` on `/auth/register`.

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

`GET /dashboard` reuses `compute_recommendations` directly to avoid a second round of DB queries: it runs the bed query and the grouped moisture, fertilizer and rainfall queries first, then awaits the forecast, and passes all of it to `compute_recommendations`.

### `app/weather/` — Weather subsystem

`get_weather_for_user` (in `service.py`) checks, in this order:
1. The in-process cache: a hit is returned as-is
2. The user's location: if none is set → `WeatherResponse(available=False, reason="no_location")`
3. The API key (`_resolve_api_key`): the user's personal OWM key, decrypted from `users.encrypted_api_key` via Fernet, else the server-level `OPENWEATHER_API_KEY` from `.env`; if neither → `WeatherResponse(available=False, reason="no_key")`

`owm.py` makes two sequential calls: geocoding API (location string → lat/lon) then One Call 3.0 (current + 8-day daily). All outbound requests carry HMAC signing headers via `_signer` (though OWM ignores them — the signing discipline is applied uniformly to all external calls). The timeout is 10 s. Any exception is caught by the service layer and returned as `available=False, reason="api_error"`.

`cache.py` is an in-process, thread-safe `dict`-backed cache with a 1-hour TTL keyed by user ID. It survives concurrent requests within a single process but does not survive restarts.

On the frontend, `WeatherWidget.tsx` renders the current conditions plus a 7-day forecast strip. It shows a frost-alert banner when `frost_alert` is set and a separate, warm-coloured heat-alert banner when `heat_alert` is set, each quoting the relevant zone threshold. Each forecast card carries a `frost risk` badge, a `heat risk` badge, or both (a day can trip both flags), and shows that day's precipitation — `precip_mm` converted to inches alongside `pop` as a percentage — only when `precip_mm > 0` or `pop >= 0.2`.

Rainfall is logged from the dashboard's own "Rainfall" section, which renders one `RainfallLogForm` per bed (amount in inches plus an optional date/time that defaults to the current time each time the form is opened); it `POST`s to `/beds/{bed_id}/rainfall`. On success it re-fetches `/dashboard`, so a logged rain event can immediately flip a `"water"` recommendation to `"no_water_rain"`. Moisture logging refreshes the dashboard too: the `MoistureCell` on each bed's summary card calls its `onLogged` callback (the dashboard's `refetch`) after a reading is saved, so recommendations reflect the new reading.

### `app/sensors/` — Sensor abstraction

`MoistureSensor` is an ABC with `read(bed_id)` and `source_name`. The module-level `_active` is a `ManualSensor` instance. To add a hardware sensor (e.g. Xiaomi Mi Flora BLE), implement the ABC and call `set_sensor(your_sensor)` at startup. The moisture router calls `get_sensor().source_name` to tag each stored reading.

### `rotate_keys.py` — Fernet key rotation

Three-phase atomic rotation script (see [Fernet key rotation](#fernet-key-rotation-1) for operational details):
1. Writes `NEW,OLD` to `.env` — app can now decrypt both
2. Re-encrypts all `users.encrypted_api_key` rows in a single DB transaction
3. Writes only `NEW` to `.env` — old key is retired

Writes to `.env` use `os.replace()` on a `.tmp` sibling for atomicity.

### Frontend architecture — `src/lib/`, `src/hooks/`, `src/components/`

**`src/lib/`** holds pure logic (no React), each module with its own Vitest file:
- `geometry.ts` — overlap, bounds, and corner-resize math used by both SVG canvases (`BedCard`, `GardenMapPage`)
- `resize.ts` — resize math: `HANDLE_SIZE`, `RESIZE_MIN_SIZE`, `HANDLE_CURSORS`, `pixelDeltaToInches()`, `resizeFromPointerDelta()` (pointer delta → clamped box), `svgScale()`, `handleAnchor()`
- `editBox.ts` — the selected shape's staged edit box. The input fields' raw strings are the state; `parseEditBox()` turns them into a numeric box (or `null` if invalid: blank or non-finite x/y, width/height ≤ 0) on every render, and `editReducer()` handles select / setField / setShape / applyBox / clear
- `dates.ts` — `todayISO()` (local `YYYY-MM-DD`), `fmtRelative()` ("5m ago"), `fmtMonthDay()` / `fmtMonthDayYear()`
- `moisture.ts` — `moistureLevel()` thresholds (dry < 25 ≤ low < 50 ≤ good < 75 ≤ wet) and `LEVEL_LABELS`

**`src/hooks/`**:
- `useAsync.ts` — load data on mount / when `deps` change, with `refetch()`; only the latest request may update state
- `useResizeGesture.ts` — four-corner drag-to-resize (interact.js) for the selected shape on either canvas
- `useMoveGesture.ts` — drag-to-move (interact.js) for a set of keyed nodes: the map's selected shape and every plant on a bed

`useAsync(load, deps)` returns `{ data, loading, error, refetch }`. It calls `load()` on mount and whenever a value in `deps` changes (like `useEffect`); `refetch()` runs it again. Only the most recent request may update state, so results from a superseded request, from before unmount, or from StrictMode's first effect run are dropped. `data` is kept while reloading and after a failed reload. `error` is the `ApiError` message, or `'Failed to load.'` for anything else, and is cleared as soon as a `refetch()` starts.

`useResizeGesture` returns `handleRefs` for the four handle `<rect>`s and attaches interact.js listeners once per `activeKey` (`null` = nothing attached), to whichever handle nodes are mounted when its effect runs. Each move proposes a box from the gesture's start box plus the accumulated pointer delta; the box is passed to `onResize` only if `isAllowed` accepts it, so a blocked resize simply stops following the pointer. Callers set `activeKey` to `null` whenever the handles are not rendered (no selection, or an invalid edit box), so the listeners move to the new `<rect>`s when the handles remount. `useMoveGesture` attaches listeners once per distinct key list to the nodes registered through its `registerNode(key, el)` ref callback; `onMove` gets each proposed position and `onEnd` the outcome (position, pixels moved, start). Both hooks read their callbacks through `useEffectEvent`, so they always see the latest render's values and re-renders never re-attach listeners mid-gesture.

**`src/components/`** holds the pages (`DashboardPage`, `GardenPage`, `GardenMapPage`, `SettingsPage`, `LoginPage`, `RegisterPage`) and the widgets and forms they use. `AppShell` is the layout route the four signed-in pages render inside: it owns the shared header (title with `LeafIcon`, Sign out) and the app's single `<nav aria-label="Main">` (Today, Garden, Map, Settings), which CSS shows as a bottom tab bar on phones and a top nav on wide screens; the page renders in its `<main>` through `<Outlet>`. The login and register screens render outside it. `DashboardPage` is the "Today" screen: a to-do list built from the recommendations (most urgent first), then weather, rainfall logging and soil moisture per bed. `SettingsPage`, `LoginPage` and `RegisterPage` were restyled to match. `bed/` and `map/` hold the presentational pieces of the two canvases (see below). `SettingsPage` only loads and gates; the form lives in `SettingsForm`, which seeds its field state from the loaded settings with `useState` initializers and mounts only once they exist.

**Data-loading rule.** Pages load through `useAsync`. The loading screen is gated on `data === undefined && error === null`, never on `loading`, because `loading` is also true during a refetch and would blank data already on screen. `data === undefined && error !== null` is the initial-load failure, which shows only a fixed error message (no form, no add controls). A failed refetch keeps the data on screen; the dashboard adds a small note for it. `GardenPage`, `GardenMapPage` and `FertilizerLogPanel` are not on `useAsync` yet (see §13); the two garden pages instead keep a `loadFailed` flag, set only by the initial load's failure, and show just the error in that case.

**Design.** The visual theme is "Night soil": calm, dark and phone-first. `src/styles/tokens.css` is the only place colors, radii, spacing and the type scale are defined (including the canvas, plant-fill and map-fill colors, chosen for WCAG 4.5:1 label contrast); `App.css`, `index.css` and the components use only those tokens. Text is set in self-hosted Manrope. Icons are inline SVG marked `aria-hidden`.

**Testing caveat.** interact.js is replaced by a recording fake in every unit test (the gesture hooks, `BedCard`, `GardenMapPage`), so real pointer behavior (drag thresholds, event deltas, browser quirks) is covered only by manual checks.

### Canvas components — `BedCard`, `GardenMapPage` and their `bed/` / `map/` pieces

Both canvases are split into one stateful parent and several presentational children. `BedCard.tsx` and `GardenMapPage.tsx` own every `useState`, `useReducer` (`editReducer`), `useRef`, effect, `useMoveGesture` / `useResizeGesture` call, handler and derived value (`editDimsValid`, `editError`, `canSaveEdit`, the add-form overlap errors, …). The components in `src/components/bed/` and `src/components/map/` only take values and callbacks as explicit typed props and return JSX: they hold no state and no effects. Refs the parent needs (`svgRef`, the selected shape's node ref, the resize `handleRefs`, the bed name input) are passed down as props, and child refs attach during commit, before the parent's effects run. The split was a pure extraction: the rendered HTML was checked byte-for-byte against the pre-split markup in every UI state (selection, edit errors, cleared dimensions, add panels, name editing).

`BedCard`'s rename save is guarded by a synchronous in-flight ref, so a blur that arrives while the Enter-triggered `updateBed` is still pending (browsers may blur an input when it becomes disabled) is ignored instead of saving twice.

### Conventions

The rules this codebase has been worked by:

- **Raw strings are the source of truth for edit fields.** Numeric inputs store exactly what was typed; a pure parser (`parseEditBox`) derives the numbers on every render, so typing is never fought (a cleared field or a partial `1.` stays as typed).
- **`useEffectEvent` is called only inside effects and event listeners**, never during render or from a child's props.
- **No new `eslint-disable`.** The only one is the documented `react-hooks/exhaustive-deps` disable in `src/hooks/useAsync.ts`, where the caller's `deps` drive the effect.
- **Refactors are proven against the old code.** Tests that pin behavior for a refactor must also pass on the pre-change code: save the diff as a patch, `git checkout --` the source files, run the new tests, `git apply` the patch, then check the re-applied files are byte-identical. A test for an intended fix must fail on the old code. For pure refactors, the rendered `innerHTML` is also compared byte-for-byte before and after in each UI state.
- **No hard-coded colors.** Components and CSS use the tokens in `src/styles/tokens.css`; a new color is added there as a token first.
- **44px minimum touch targets on phones** for buttons, inputs and sliders.
- **Button names: label-in-name, plus the item.** A button's accessible name must contain its visible text and name the item it acts on (e.g. "Log rainfall for North bed", "Cancel moisture log for North bed").
- **No emoji as icons.** Icons are inline SVG with `aria-hidden="true"`; the button's accessible name carries the meaning.
- **Styling-only steps are proven with byte-identical HTML.** A change meant to touch only styling is checked by comparing the rendered HTML before and after; it must be byte-identical.
- **Stage new files explicitly.** `git add -u` stages only files Git already tracks and skips new (untracked) ones, so `git add` new files, such as new test files, by name.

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
token_version        INTEGER     NOT NULL DEFAULT 0  -- embedded in JWTs as `ver`; incremented on logout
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

Containers are freestanding pots/planters that are not tied to any Bed. They get their own position on the whole-garden canvas, which is rendered and edited by `GardenMapPage.tsx` (place, drag, resize, edit, delete).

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
| `d6a60869882b` | Added `containers` table (freestanding pots/planters) |
| `783b7eac7150` | Migrated `beds` and `plant_placements` from grid_row/grid_col to inches-based CAD coordinates |
| `4db54b5f92e1` | Added `plants.heat_sensitive` (server_default `0`); created `rainfall_logs` table |
| `431e375d40c7` | Data only, no schema change; backfilled 10 heat-sensitive plants |

The table is in `down_revision` chain order (`19aacb750444` → … → `431e375d40c7`), which is the order `alembic upgrade head` applies them.

The first revision, `19aacb750444`, is not a full initial schema: it alters tables that `Base.metadata.create_all()` had already created. So `alembic upgrade head` cannot build a database from nothing (on an empty file it stops with `NoSuchTableError: moisture_readings`), and a new database is created by the app instead. Alembic's `render_as_batch=True` is required because SQLite does not support `ALTER TABLE ADD COLUMN` with constraints in-place; batch mode drops and recreates the table.

#### How the database is created and upgraded

At startup, `init_database()` (`app/db_init.py`) looks at the database before anything else touches it:

| Database | What startup does |
|----------|-------------------|
| No app tables (new install, missing or empty file) | Creates the schema from the models and records the head revision in `alembic_version`. The models are the head schema: the migration chain applied to an older database produces the same tables, columns, indexes, constraints and server defaults (`compare_metadata` reports no difference; only the position of `plants.heat_sensitive` among the columns differs). |
| App tables and an `alembic_version` row at head | Nothing. |
| App tables and an older `alembic_version` row (a revision in this code's chain) | Nothing is created or changed, and the app refuses to start. The error, logged and raised, says to back up the database and run the alembic upgrade, and points to Section 12, *Updating*. (Before this, startup logged a warning, went on, and then failed in plant seeding on a missing column.) |
| App tables and an `alembic_version` row that is not in this code's chain | Nothing is created or changed, and the app refuses to start. The database comes from newer or different code (for example, the code was rolled back after an upgrade), so `alembic upgrade head` cannot help: check out the code that matches the database, or restore a backup taken with this code. |
| App tables but no `alembic_version` row | See [Databases without a migration version](#databases-without-a-migration-version). |

No migration ever runs at startup: an existing database changes only when someone runs `alembic upgrade head` after a backup (Section 12, *Updating*). Before this, startup called `create_all()` on every start, which added new tables to a database at an older revision; the later `alembic upgrade head` then failed with "table rainfall_logs already exists".

Startup writes the version row through alembic's `MigrationContext` and does not use alembic's command API: that would run `migrations/env.py`, whose `logging.config.fileConfig()` call disables the app's loggers and removes the handlers that carry the sensitive-data filter. Run `alembic` commands from the shell, not from the app.

#### Databases without a migration version

A database created by the app before this change (any README fresh install) has the app tables but no `alembic_version` row, so `alembic upgrade head` fails on it. Its revision cannot be read from the database: it is whatever the models were when the tables were first created, plus any tables a later `create_all()` added. At startup:

- **It matches the current models exactly** (`compare_metadata` finds no difference): it is at head, so startup records head. This is the usual case for an install created from the current code.
- **Anything differs:** startup leaves it unchanged and logs an error. Do not stamp it with a guessed revision. Take a backup (`python backup_db.py`), then compare it with each revision's schema, or create a new database with the current code and copy the rows across. Startup does not try either.

#### Downgrades

Downgrading is not part of normal operation; restore a backup instead. Migration `783b7eac7150` in particular is one-way in practice: its downgrade maps beds and placements back to the old grid columns with every position set to (0, 0), and it fails when a bed has more than one placement (the old schema allowed only one placement per grid cell). Take a backup before any downgrade that crosses it.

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

**`BedCreate`**: `{name: str (1–200 chars, trimmed), width_inches: float (>0), height_inches: float (>0), x_inches: float (≥0, default 0.0), y_inches: float (≥0, default 0.0), notes?: str (max 2000)}`.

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

Containers are freestanding pots/planters — not tied to any Bed. They have their own `x_inches`/`y_inches` position on the whole-garden canvas (`GardenMapPage.tsx`). Creating or updating a bed or container checks for collisions against every other bed and container the user owns (not just other containers); an overlap returns `409` naming the conflicting entity. If `x_inches`/`y_inches` are omitted on create, a free position is auto-placed instead of defaulting to `(0, 0)`. There is still no bounds check — the canvas itself is unbounded by design.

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

**`WeatherResponse`**: `{available: bool, reason: "no_key"|"no_location"|"api_error"|null, location_name: str|null, zone: str|null, current: CurrentConditions|null, forecast: ForecastDay[], frost_alert: bool, frost_threshold_f: float, heat_alert: bool, heat_threshold_f: float, cached_at: datetime|null}`.

**`ForecastDay`**: `{date: str, min_f: float, max_f: float, description: str, icon: str, frost_risk: bool, heat_risk: bool, precip_mm: float, pop: float}`. `precip_mm` is the day's forecast precipitation in mm (0.0 when none is forecast); `pop` is OWM's probability of precipitation (0.0–1.0).

`frost_alert` is `true` if `current.temp_f <= frost_threshold_f` OR any of the next 3 forecast days has `frost_risk: true` (`frost_risk` is `min_f < frost_threshold_f`).

`heat_alert` is the mirror image: `true` if `current.temp_f >= heat_threshold_f` OR any of the next 3 forecast days has `heat_risk: true` (`heat_risk` is `max_f >= heat_threshold_f`).

`zone` is the user's USDA zone that `frost_threshold_f` and `heat_threshold_f` were derived from (the weather widget's alerts show it, e.g. "Zone 6a threshold for your zone"). The cached response is dropped whenever `PATCH /settings` changes the zone, location or API key.

The endpoint never returns an HTTP error for weather failures — it always returns 200 with `available: false` and a `reason`. A failed OpenWeatherMap call is logged as one ERROR line with the exception class name and HTTP status code only — never the exception text, traceback or request URL, which carry the API key and the location.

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

Query strategy: one `selectinload` query for beds + placements + plant names, then three grouped aggregate queries (latest moisture per bed, recent rainfall per bed, latest fertilizer per placement), then one weather fetch — a fixed number of DB round trips regardless of bed/placement count, and at most 1 OWM call (cache hit is 0).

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

JWTs are signed with `JWT_SECRET_KEY` using an HMAC algorithm only: HS256 by default, HS384 or HS512 if `JWT_ALGORITHM` is set (validated at startup). The algorithm is never taken from the token. Payload: `{"sub": "<user_id>", "ver": <token_version>, "exp": ..., "iat": ..., "type": "access"}`. Default expiry: 60 minutes.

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
- `username` is validated against `r"[A-Za-z0-9_-]+"` (no spaces, no special chars) (`RegisterRequest.validate_username` in `backend/app/schemas/auth.py`)
- `password` is capped at 128 characters on both register and login to prevent DoS via bcrypt with long inputs
- `moisture_pct` is `ge=0.0, le=100.0` (`MoistureCreate` in `backend/app/schemas/moisture.py`)
- `rainfall_in` is `ge=0.0` (`RainfallLogCreate` in `backend/app/schemas/rainfall.py`)
- `x_inches`/`y_inches` are `ge=0.0`; `width_inches`/`height_inches` are `gt=0.0`; `shape` is validated against `{"rectangle", "circle"}`
- `zone` is validated against `VALID_ZONES` (the 18 valid USDA zone strings)
- `api_key` is capped at 256 characters; `location` at 200 characters
- `read_at`/`logged_at` must not be more than 5 minutes in the future

Validation errors return HTTP 422 with the generic body `{"detail": "Invalid request data."}`. The raw Pydantic error (which includes the submitted value in `input`) is stripped before logging (`validation_error_handler` in `backend/app/main.py`).

### SQL injection protection

All DB access uses SQLAlchemy ORM queries or parameterised `text()` calls with `.bindparams()`. Raw string interpolation into SQL is never used.

### CORS

`CORSMiddleware` is configured with `allow_origins=settings.allowed_origins_list` — a parsed list from the `ALLOWED_ORIGINS` env var. Wildcards are never used. Unknown origins are not reflected. Allowed methods: `GET, POST, PUT, DELETE, PATCH`. Allowed headers: `Authorization, Content-Type, X-CSRF-Token`.

In production behind Caddy the page and the API share one origin, so the app's own requests never use CORS, and `ALLOWED_ORIGINS` is left empty: no other origin gets CORS access.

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

The middleware catches unhandled exceptions and returns a generic 500 response *with security headers* (`SecurityHeadersMiddleware.__call__` in `backend/app/middleware/security_headers.py`). This matters because FastAPI's `ServerErrorMiddleware` sits outside the middleware stack and would bypass header injection.

The middleware covers API responses only. In production Caddy serves the frontend's HTML, JS, CSS and fonts, and `backend/deploy/Caddyfile` sets the same five headers on them, with one difference: the CSP is `default-src 'self'; img-src 'self' https://openweathermap.org`, because the weather widget loads its icons from `openweathermap.org`. The built frontend has no inline scripts or `<style>` blocks, its fonts are self-hosted (`@fontsource/manrope`, bundled into `assets/`), and React sets `style` props through the DOM, which CSP allows. `tests/test_deployment.py` checks that the Caddyfile's headers match the middleware's.

### Error response sanitisation

- All unhandled exceptions return `{"detail": "An internal error occurred."}` — no stack traces, no file paths, no exception messages.
- All JWT errors return `{"detail": "Invalid or expired token."}`.
- All auth failures return `{"detail": "Invalid credentials."}` — locked accounts, wrong passwords, and nonexistent users are indistinguishable.
- `RequestValidationError` returns `{"detail": "Invalid request data."}`.

### Account lockout (brute force protection)

After 5 consecutive failed login attempts, `locked_until` is set to `now + 15 minutes`. Subsequent login attempts (including correct passwords) return 401 until the lock expires. The lock check runs *before* `verify_password`, so the failure counter does not increment while the account is locked (`login` in `backend/app/routers/auth.py`).

### Timing attack prevention

`dummy_verify(password)` (`backend/app/auth/hashing.py`) runs a full bcrypt comparison against `_DUMMY_HASH` (computed once at module load) when the username is not found. This ensures that the "user not found" path takes approximately the same time as the "user found, wrong password" path, preventing username enumeration via response timing.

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

`RequestSigner` is used for all outbound OWM HTTP requests (the module-level `_signer` in `backend/app/weather/service.py`). The signing headers bind the method, timestamp (±60 s window), endpoint path, key ID, and a 16-byte random nonce. Constant-time `hmac.compare_digest` is used for the HMAC comparison. Nonces are stored and replays are rejected. The `require_signed_request(signer)` FastAPI dependency (`backend/app/dependencies/signing.py`) can protect inbound endpoints (e.g. for a future sensor push API).

### TLS enforcement (production)

In the supported setup Caddy terminates HTTPS (see [Deployment](#12-deployment)) and `.env` sets `TLS_TERMINATED_BY_PROXY=true`. Without that flag, production requires the app's own certificate, in two layers:
1. `Settings.validate_production_requirements` (pydantic `model_validator`) raises `ValidationError` at startup if `ENV=production`, `TLS_TERMINATED_BY_PROXY` is false and either SSL path is empty.
2. `check_production_https(settings)` (`backend/app/startup.py`) checks that the cert files actually *exist on disk* before the server accepts connections (skipped when the flag is true).

The flag changes only which of the two is required. Everything that exists because the browser talks HTTPS depends on `ENV=production` alone: the `Secure` and `SameSite=Strict` cookie attributes and the HSTS header (`tests/test_proxy_tls.py` starts the app in production with the flag and checks both).

### Log sanitisation

`_SensitiveDataFilter` (`backend/app/logging_config.py`) is applied to both the rotating file handler and the console handler. It redacts any `LogRecord` attribute whose name contains any of `{password, api_key, token, secret, fernet, jwt, key, credential}`. If `record.args` is a dict, keys matching those terms are also redacted. `setup_logging()` also pins the `httpx` and `httpcore` loggers to WARNING regardless of `LOG_LEVEL`: at INFO they log full request URLs, which for OpenWeatherMap include the `appid` API key and the location query (covered by `tests/test_logging.py`). As a second layer, the filter scrubs message text, tracebacks and stack text: any `appid=` value, and the `q`, `lat` and `lon` values inside an `openweathermap.org` URL, are replaced with `[REDACTED]` before a handler writes the record (`scrub_sensitive_text`; tests in `tests/test_logging.py`). Other free-form text is not scrubbed, so code must still not log secrets.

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
User=garden              # runs as unprivileged garden service account
PrivateTmp=true          # private /tmp namespace
NoNewPrivileges=true     # process cannot gain new privileges
ProtectSystem=strict     # the whole filesystem is read-only to the service ...
ReadWritePaths=/opt/garden-dashboard/backend   # ... except this directory
ProtectHome=true         # /home, /root and /run/user are inaccessible
PrivateDevices=true      # no access to physical devices
```

uvicorn binds `127.0.0.1:8000`, an unprivileged port, so no capabilities are granted. `/opt/garden-dashboard/backend` is writable because the service writes `garden.db` and SQLite's `garden.db-journal` next to it, and `logs/`. `garden-backup.service` has the same lines; it also writes `backups/` (inside that directory) and stages the snapshot in its private `/tmp`. If `DATABASE_URL`, `LOG_FILE` or `BACKUP_DIR` point outside `/opt/garden-dashboard/backend` (for example backups on a USB drive), add those directories to `ReadWritePaths` in the unit. These units have not yet been run on a Pi.

### Dependency vulnerability posture

All Python dependencies are pinned to exact versions: runtime packages in `requirements.txt`, test and audit tools in `requirements-dev.txt`. `pip-audit -r requirements.txt` and `npm audit --omit=dev` were last run on 2026-12-08 and reported no known vulnerabilities in the runtime dependencies; the full `npm audit` (dev dependencies included) also reported 0 that day. The CI `audit` job re-runs both runtime audits on every push and pull request (see [Continuous integration](#continuous-integration)). The recommended update process is one package at a time with test suite validation before merging. Manual vulnerability scanning is available via pip-audit (see [Vulnerability scanning](#vulnerability-scanning-pip-audit) in Section 12) — run periodically and before each deployment. `.github/dependabot.yml` is configured to open weekly update pull requests for pip, npm and GitHub Actions; like the CI workflow, it had not yet run on GitHub at the time of writing (the repository had not been pushed).

### HTTP rate limiting

HTTP Rate limiting is applied per-IP via `slowapi`: global default of 120 requests/minute, tightened to 10/minute on `/auth/login` and 5/hour on `/auth/register`. No fail2ban integration.

Behind Caddy every request reaches uvicorn from `127.0.0.1`. The service unit runs uvicorn with `--proxy-headers --forwarded-allow-ips=127.0.0.1`, so uvicorn replaces the client address with the one in Caddy's `X-Forwarded-For` header, and the limiter and the login/lockout logs see the real client. The app code itself never reads `X-Forwarded-For`; a request from any other address cannot set it.


### Session revocation (token versioning)

Every user has a `token_version` integer (default 0) stored in the database. Each issued JWT embeds the user's current `token_version` as the `ver` claim. On every `POST /auth/logout`, the server increments `token_version` and commits it before clearing the cookies. On every authenticated request, `get_current_user` compares the token's `ver` claim against the stored value; a mismatch returns 401 immediately.

This means logout is effectively "logout everywhere" — all tokens previously issued for that user (including any cached by other clients or devices) are invalidated at once. There is no per-device or per-session granularity; that is intentional for this single-household deployment.

`POST /auth/logout` requires a valid session. A request with no cookie or an already-invalidated token returns 401.

### Known non-hardened areas

- **Nonce store is in-process memory** — cleared on restart. In a multi-process deployment (not currently used — single worker), replay protection would be ineffective.

---

## 10. Testing

### Backend

**Framework**: `pytest` 9.1.0 with `pytest-asyncio` 1.4.0 (`asyncio_mode = auto`).

**Total collected**: **831 tests** across 29 test files.

**Test database**: Each test file creates its own `create_engine("sqlite:///:memory:", poolclass=StaticPool)` and overrides `get_db` via `app.dependency_overrides`. Tables are created before each test and dropped after via an `autouse` fixture. This gives full isolation without touching the real `garden.db`.

**Test client**: `fastapi.testclient.TestClient` (Starlette/httpx under the hood), created with `raise_server_exceptions=False` so 500 responses are returned as HTTP responses rather than propagated as Python exceptions.

### Test coverage by file

| File | What's covered |
|------|----------------|
| `test_auth.py` | Registration (valid, duplicate, invalid username/password), login (success, wrong password, unknown user), lockout (5 failures, lock blocks correct pwd, counter invariant while locked, lock expiry, counter reset), protected routes (valid/missing/invalid/expired/tampered tokens) |
| `test_security_foundation.py` | All 5 security headers on success/404/500, global exception handler (generic message, no traceback/path leakage), CORS (unknown origin blocked, allowed origin reflected, preflight) |
| `test_signing.py` | `sign()` header structure, `verify()` accept/reject (expired past/future, wrong key, bad timestamp, tampered sig, wrong endpoint, wrong method, different secrets, replay, nonce not consumed on bad sig), anomaly logging, FastAPI dependency integration |
| `test_deployment.py` | Settings validator (production requires both SSL paths), `check_production_https` (missing cert/key/both, files exist, dev/test no-op, error message content), systemd unit assertions (`garden.service` bound to `127.0.0.1:8000` with `--proxy-headers --forwarded-allow-ips=127.0.0.1`, no TLS flags, port 443 or capabilities; both units: `ProtectSystem=strict`, `ProtectHome`, `PrivateDevices`, exactly one `ReadWritePaths`), `deploy/Caddyfile` (placeholder host, `/api/*` prefix stripped to `127.0.0.1:8000`, `dist/` root, gzip, security headers equal to the middleware's apart from the CSP's `img-src`), production endpoint policy (docs/redoc/crash absent) |
| `test_proxy_tls.py` | `TLS_TERMINATED_BY_PROXY`: config matrix (production without certs fails without the flag and passes with it, with certs passes, development/test unaffected either way), the flag read from the environment, `check_production_https` skipped with the flag; the real app started in a subprocess with `ENV=production`, the flag and no cert files (temporary database): it starts, cookies are `Secure` + `SameSite=Strict`, HSTS is sent, `/docs` is absent; without the flag it refuses to start |
| `test_rotate_keys.py` | No-op rotation, single key plaintext preservation, old key cannot decrypt new ciphertext, no .tmp file left behind, multiple users, MultiFernet chain, repeated rotation, DB failure rollback (transition state in .env), missing .env/key error exits |
| `test_migrations.py` | On temporary database files: app startup on an empty or missing file ends at head, `alembic upgrade head` is then a no-op, and the schema matches the models; a `create_all()`-only database is stamped only if it matches the models exactly; a database at an older revision is not changed at startup; the two latest migrations upgrade a hand-written database at `783b7eac7150` with sample rows (rows kept, `heat_sensitive` backfilled, `PRAGMA foreign_key_check` clean, no drift); the chain has one base and one head; startup never calls `logging.config.fileConfig` and the app's loggers and sensitive-data filter survive |
| `test_backup.py` | `backup_db.py`: archive contents (db + .env), `VACUUM INTO` integrity failure handling, retention pruning to 14, `700`/`600` permissions on dir and archives |
| `test_rate_limiting.py` | `10/minute` login limit, `5/hour` register limit, `120/minute` global default, CORS headers present on the 429 response |
| `test_garden.py` | Bed CRUD, auth on all routes, cross-user isolation (can't read/modify other user's beds), placement CRUD, position conflict (409), cascade delete |
| `test_geometry.py` | Pure geometry helpers: rect/rect, circle/circle, rect/circle overlap, dispatch by shape, `fits_within_bounds` |
| `test_canvas_collision.py` | Bed/container collision on create and update, cross-user isolation, auto-placement when position omitted |
| `test_container.py` | Container ORM model: creation, nullable plant, CHECK constraints, FK enforcement, cascades, relationships |
| `test_containers.py` | `/containers` API: create, list, update, delete, ownership |
| `test_plants.py` | List all plants, zone filter |
| `test_moisture.py` | Submit reading, list readings with limit, get latest (null/present), input validation (out-of-range moisture_pct, future read_at) |
| `test_rainfall.py` | Submit log, list logs with limit, ownership isolation, cascade delete, input validation (negative rainfall_in, future logged_at) |
| `test_fertilizer_log.py` | Create/list/delete logs, ownership chain (bed → placement → log) |
| `test_recommendations.py` | All five rule functions (watering/frost/heat/fertilizer/zone), precip_mm/pop-aware rain detection, service aggregation |
| `test_dashboard.py` | Dashboard aggregation with beds/moisture/recommendations |
| `test_weather.py` | 401 unauthenticated, available=False for no_location/no_key/api_error, full success response, frost_alert + heat_alert logic, OWM JSON parsing (heat_risk, precip_mm/pop incl. missing-key defaults), cache hit/miss/invalidation, cache cleared for that user only when `PATCH /settings` changes zone, location or key, `zone` in the response, user key priority over server key |
| `test_heat.py` | `heat_threshold_f` per zone tier (3–11), "3a"/"3b" map to same threshold, default on parse failure |
| `test_settings.py` | GET settings, PATCH zone/location/api_key (set/clear), invalid zone rejected |
| `test_models.py` | ORM model field integrity |
| `test_config_jwt_algorithm.py` | `Settings.JWT_ALGORITHM` validation: HS256 (default), HS384 and HS512 accepted; any other algorithm rejected at startup |
| `test_jwt_characterization.py` | Characterization of `create_access_token` / `decode_access_token` / `get_current_user` with hand-built tokens (no JWT library): issued claims and header, expiry with no leeway, tampered/malformed/other-secret tokens, token version, a different HMAC algorithm and `alg: none` rejected, required and malformed claims, legacy tokens |
| `test_logging.py` | `setup_logging` keeps the `httpx`/`httpcore` loggers at WARNING whatever `LOG_LEVEL` is, so OWM URLs carrying the API key are never logged; the filter scrubs `appid` and OWM `q`/`lat`/`lon` values from messages, args and tracebacks, and leaves unrelated text alone |
| `test_weather_error_logging.py` | For OWM 401, 429, 500, timeout and connection error: no log record (message, args, traceback) and no log file line contains the API key or the location; the failure is logged once with class name and status, no traceback; `GET /weather` still returns `api_error` |
| `test_csrf.py` | CSRF middleware: matching token accepted; same-length wrong, different-length, missing, empty and non-ASCII header rejected with 403 (not 500); missing cookie rejected; no check without a session cookie; `/auth/` exempt |

### Running backend tests

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt  # pytest + pytest-asyncio (once per venv)
pytest                    # run all 831 tests
pytest -v                 # verbose output
pytest tests/test_auth.py # single file
pytest -k "lockout"       # by keyword
```

`conftest.py` sets all required env vars (`ENV=test`, `SECRET_KEY`, `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `DATABASE_URL=sqlite:///:memory:`, etc.) before any app module is imported, so no `.env` file is needed to run the test suite.

### Frontend

**Framework**: Vitest 4.1.9 with `jsdom`, `@testing-library/react`, and `@testing-library/user-event`. Config lives under the `test` key in `vite.config.ts` (`environment: 'jsdom'`, `setupFiles: ['src/test/setup.ts']`). `src/test/setup.ts` registers the `@testing-library/jest-dom` matchers and runs RTL `cleanup` after each test.

**Total collected**: **308 tests** across 26 test files.

| File | What's covered |
|------|----------------|
| `src/App.test.tsx` | Under `MemoryRouter` with the four pages stubbed and `api/auth` mocked; the real `AppShell` and `LoginPage` render. Each route renders its page; an unknown path redirects to the dashboard; navigating from a page changes the rendered page; logged out (`getMe` rejects) shows the login screen at every path, including an unknown one; Sign out (in the real `AppShell`) then logging in again lands on `/`, not the last page |
| `src/lib/geometry.test.ts` | `fitsWithinBounds`, `shapesOverlap` (rect/rect, circle/circle, rect/circle), `resizeCorner` |
| `src/lib/dates.test.ts` | `todayISO` returns the local calendar date (late evening / just after midnight); `fmtRelative` boundaries (just now, minutes, hours, days, future → "just now", unparseable → `''`); `fmtMonthDay` / `fmtMonthDayYear` read `YYYY-MM-DD` as a local date |
| `src/lib/moisture.test.ts` | `moistureLevel` on both sides of each threshold (0, 24/25, 49/50, 74/75, 100); `LEVEL_LABELS` |
| `src/lib/resize.test.ts` | Resize constants; `pixelDeltaToInches` (scale before px/in, per axis); `resizeFromPointerDelta` hand-computed boxes and the minimum-size clamp for each corner at map (2 px/in) and bed (4 px/in) scales; `svgScale`; `handleAnchor` |
| `src/hooks/useResizeGesture.test.tsx` | With a recording fake `interactjs`: nothing attached while `activeKey` is `null`; four start/move attachments otherwise; unset + re-attach when `activeKey` changes, unset on `null` and unmount; candidate box from start box + scale + accumulated delta; `isAllowed` rejection skips `onResize`; per-corner deltas; latest callbacks used without re-attaching |
| `src/lib/editBox.test.ts` | `parseEditBox`: decimals, negative x/y, `"1."`/`"1e2"`/padded values, `"-"` and `Infinity` invalid, width/height ≤ 0 or blank invalid, blank x/y invalid but `"0"` valid; `fieldsFromBox`; `editReducer`: select, setField, setShape, applyBox, applyBoxIfTarget (identity match), clear, null-state no-ops, no input mutation |
| `src/hooks/useMoveGesture.test.tsx` | With a recording fake `interactjs`: attach per registered key, skip keys without a node, unset + re-attach only when the key list changes; latest callbacks used without re-attaching, even mid-gesture; `getStart` returning `null` makes the gesture a no-op; position from start + scale + accumulated delta, per key; `snap`; `onEnd` position/`movedPx`; no `end` listener without `onEnd` |
| `src/hooks/useAsync.test.ts` | Loading → data; `ApiError` message vs generic `'Failed to load.'`; `refetch()` reloads and keeps previous data meanwhile; a slower earlier request (after a deps change or `refetch()`) doesn't overwrite a newer one; StrictMode double effect; no console error after unmount (React 19 ignores post-unmount `setState` silently, so the race tests are what actually exercise the cancel flag) |
| `src/components/__tests__/AppShell.test.tsx` | One `<nav aria-label="Main">` with the four links and their routes; only the current link is marked current at each path; clicking a link navigates; Sign out calls the handler; the child route renders inside `<main>`; the shell is not shown on the login screen |
| `src/components/__tests__/LoginPage.test.tsx` | Renders fields + button, `successMessage` with `role="status"`, calls `onLogin` on success, renders `ApiError` with `role="alert"` without calling `onLogin`; mocks `api/auth` `login()` |
| `src/components/__tests__/RegisterPage.test.tsx` | Renders fields + button, client-side password-mismatch guard (no `register()` call), calls `onRegistered` with trimmed username, renders `ApiError` with `role="alert"`; mocks `api/auth` `register()` |
| `src/components/__tests__/RainfallLogForm.test.tsx` | Form toggles open/closed; empty, negative, and future-time entries rejected inline with no API call; valid submit sends `{ rainfall_in, logged_at }` (local time → ISO), calls `onLogged` once, shows "Logged"; `ApiError` message shown without `onLogged`; Save disabled ("Saving…") while pending; "When" defaults to the current time each time the form is opened; with two beds' forms open, each Cancel button is named for its bed and cancels only that form |
| `src/components/__tests__/MoistureWidget.test.tsx` | Loading marker → latest reading with level label and relative age; "No readings yet" for `null`; saving sends the slider value and shows the new reading; `ApiError` and generic save errors shown with the form left open; a saved reading is not overwritten by a slower initial load; a failed load shows "Couldn't load moisture.", and saving afterwards still works and clears it |
| `src/components/__tests__/GardenMapPage.test.tsx` | Characterization tests under `MemoryRouter`: load-failure banner; select/Cancel; bed Save payload (exactly the four numbers) and re-render; overlap error disables Save; container Save payload (trimmed name, shape, plant/date or nulls; "— none —" clears and disables the date); delete with confirm cancelled/accepted; Save failure (`ApiError` message, generic fallback) keeps the selection; add flow (clicked position, overlap disables Add, `createBed`/`createContainer` payloads); resize and drag-to-move via the fake interact.js, including blocking at a neighbor; blank X invalid; selection reloads saved values; a failed load shows only the error (no map, no add flow); a failed add keeps the map and form; the click after a drag-move: swallowed right after a real drag (the shape stays selected), deselects with no drag, after more than 100 ms, or after a drag of 3 px or less |
| `src/components/__tests__/DashboardPage.test.tsx` | With `api/dashboard` and `api/moisture` mocked and `WeatherWidget` / `RainfallLogForm` stubbed: "Loading dashboard…" then recommendations and beds; initial failure shows the fixed alert with no beds; logged rainfall or moisture refetches; no loading screen while a refresh is pending; a failed refresh keeps the data and shows the `role="status"` note, which hides during a retry; a logged reading shows at once, then the server value; newer refresh responses win over older ones; Today layout: the "Today" h1, section order (To do, weather, rainfall, Soil moisture), each recommendation's message, bed/plant, priority and kind tag, most urgent first, and the empty state |
| `src/components/__tests__/WeatherWidget.test.tsx` | Frost and heat alerts read "(Zone 7a threshold for your zone)." with the zone from the response, both together, and "(Threshold for your zone)." without a zone |
| `src/components/__tests__/SettingsPage.test.tsx` | Loading → zone/location from the load; save sends the trimmed edited values and shows "Settings saved."; a failed save keeps the typed values; after a failed load there is no form and `patchSettings` is never called |
| `src/components/__tests__/GardenPage.test.tsx` | With `BedCard` and `WeatherWidget` stubbed: a card per loaded bed; a failed add keeps the page and form with the error; after a failed load only the error shows (no "+ Add Bed", no bed list) |
| `src/components/__tests__/BedCard.flows.test.tsx` | Characterization tests: select/edit/Save payload incl. shape; "Would go outside the bed" / "Would overlap another plant" disable Save; drag-to-move drop persists rounded to 2 decimals, invalid drop shows "Can't drop there" with no API call; resize blocked at the bed edge and at a neighbor; Remove plant; add-plant payload from the clicked x/y; rename: Enter saves once with the trimmed name, a blur during the in-flight save is ignored, Escape reverts without saving, the guard clears after a successful and after a failed save |
| `src/components/__tests__/BedCard.resizeHandles.test.tsx` | Regression: after Width (or Height, via 0) is cleared and retyped, the four new handle `<rect>`s get live interact.js attachments and the old ones are unset |
| `src/components/bed/__tests__/*.test.tsx` | `PlacementEditPanel`, `AddPlantPanel`: labels and values, onChange receives the typed value, button callbacks, busy disables everything ("Saving…"/"Adding…"), Save/Add follow `canSave`/`canAdd`, error text only when provided |
| `src/components/map/__tests__/*.test.tsx` | `BedEditPanel`, `ContainerEditPanel`, `AddFlowPanel`, `AddBedForm`, `AddContainerForm`: same checks as the bed panels, plus the Planted date disabled when no plant is chosen and the chooser/children of `AddFlowPanel` |

```bash
cd frontend
npm test                  # run all 308 tests once (vitest run)
npm run test:watch        # re-run on change (vitest)
```

### End-to-end smoke tests

Three Playwright specs in `frontend/e2e/` drive the real app in Chromium at a 390x844 phone viewport: the Today screen after login (heading, bottom navigation, section labels, weather fallback), dragging a bed on the Garden Map with real mouse input (it stays selected, Save persists the new X/Y, reload shows it), and logging soil moisture from a dashboard bed card (the reading shows and the dashboard is refetched). The global setup starts a separate backend on port 8765 with `backend/.venv/bin/python`, or with the interpreter named by the `E2E_PYTHON` environment variable (an absolute path to a Python that has `backend/requirements.txt` installed; CI sets it), with its working directory and SQLite file in a fresh temp directory (so `backend/.env`, `garden.db`, logs and backups are never touched), plus a Vite dev server on port 5174 proxying `/api` to it via `API_PROXY_TARGET`. It registers and logs in a fresh account once through the real UI with a random password, saves the cookies for all tests, and deletes the temp directory and session on teardown. No weather key is set, so no third-party calls are made. It refuses to start if either port is in use.

```bash
cd frontend
npx playwright install chromium   # first time only
npm run e2e                       # 3 tests; reports in playwright-report/, failure artifacts in test-results/
```

**Conventions**: no global test APIs — import `describe`/`it`/`expect`/`vi` explicitly from `vitest`. Anything that depends on the current time uses `vi.useFakeTimers()` + `vi.setSystemTime()` and restores real timers in `afterEach`; in component tests that use user-event, fake only the clock with `vi.useFakeTimers({ toFake: ['Date'] })` so user-event's own timers keep running. Build local-time dates with the `new Date(y, m, d, …)` constructor rather than ISO strings so tests don't depend on the machine's timezone. Hooks are tested with `renderHook` from `@testing-library/react`; to control when an async load settles, return a promise from a small `deferred()` helper and resolve it inside `act()` (see `useAsync.test.ts`). For components that call an API function inside a click/submit handler (not on mount), mock the relevant `src/api/*.ts` module with `vi.mock()` at the top of the test file (see `LoginPage.test.tsx`). For datetime-local and range inputs, set the value with `fireEvent.change` rather than typing. **Components that fetch on mount** use the same `vi.mock()` of the API module, reset with `vi.resetAllMocks()` in `beforeEach`; each test sets the mount call's result (`mockResolvedValue`/`mockRejectedValue`), asserts the loading state synchronously right after `render`, then `await`s a `findBy*` query for the loaded state before interacting, so no state update lands outside `act()` (see `MoistureWidget.test.tsx`). **Canvas tests** mock `interactjs` with a recording fake (each `draggable()` call stores the node, its listeners and an `unset()` spy; see `useResizeGesture.test.tsx`) and drive gestures by calling those listeners inside `act()`. They stub `SVGElement.prototype.getBoundingClientRect` to report each element's own `width`/`height` attributes at `(0, 0)`, since jsdom reports zero size; that makes the screen-to-SVG scale 1, so expected inches can be hand-computed (written in comments next to each expectation). Characterization tests that pin down behavior which may be a bug are marked with a `// CURRENT BEHAVIOR, possibly a bug:` comment, so a later fix knows to flip them.

### Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request against `main`, and can be started by hand (`workflow_dispatch`), with a read-only token. A weekly schedule (Mondays 07:23 UTC) runs only the audit job, so new advisories show up even without pushes; the other jobs skip scheduled runs. A newer run on the same branch or PR cancels the one in progress. **At the time of writing it had not yet run on GitHub**: the repository had not been pushed, and the local branch is `master`, which the triggers do not match. Four jobs run on `ubuntu-latest`, each with a 15-minute timeout (e2e: 20):

- **backend**: Python from `.python-version` (3.11), `pip install -r backend/requirements-dev.txt`, then `pytest` in `backend/`.
- **frontend**: Node from `.nvmrc` (24); in `frontend/`: `npm ci`, `npx eslint .`, `npm run build`, `npx vitest run`.
- **e2e**: runs after backend and frontend pass. Installs `backend/requirements.txt` and the frontend packages, runs `npx playwright install --with-deps chromium`, then `npm run e2e` with `E2E_PYTHON` set to that Python. It uses the same global setup as a local run: a throwaway backend whose SQLite database, logs and backups live in a temp directory, no `.env`, and no weather key. On failure, `playwright-report/` and `test-results/` are uploaded as an artifact kept for 7 days.
- **audit**: `pip-audit -r backend/requirements.txt` and `npm audit --omit=dev` (in `frontend/`), failing on any finding. No other job depends on it, so a new advisory does not block the tests.

`.github/dependabot.yml` opens weekly update pull requests for pip (`backend/`), npm (`frontend/`) and GitHub Actions, with minor and patch updates grouped per ecosystem.

To run each job's commands locally, from the repo root with the backend venv active:

```bash
# backend
pip install -r backend/requirements-dev.txt
(cd backend && pytest)

# frontend
(cd frontend && npm ci && npx eslint . && npm run build && npx vitest run)

# e2e (uses backend/.venv by default; E2E_PYTHON picks another interpreter)
(cd frontend && npx playwright install chromium && E2E_PYTHON="$(command -v python)" npm run e2e)

# audit
pip-audit -r backend/requirements.txt
(cd frontend && npm audit --omit=dev)
```

`--with-deps` is left out locally: it installs Linux system packages with `sudo`, which only the CI runner needs.

---

## 11. Local Development Setup

### Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.11+ |
| Node.js | 24 LTS recommended (build and tests run on v24.15.0); minimum 20.19, 22.12, or 24+ (Vite 8, Vitest 4, React Router 7) |
| npm | 9+ |

The repo root pins the versions CI uses: `.nvmrc` (Node 24; run `nvm use`) and `.python-version` (Python 3.11, the Raspberry Pi OS Bookworm version; read by pyenv and uv). Newer Python versions work for development.

### 1 — Clone and configure

```bash
git clone https://github.com/samsechman/garden-dashboard.git garden-dashboard
cd garden-dashboard/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

The virtualenv comes first because the Fernet key command below needs the `cryptography` package, which a system Python usually does not have. With the virtualenv active, generate secrets and fill in all `REPLACE_WITH_*` placeholders in `.env`:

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

Still in `backend/` with the virtualenv active:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

On first start the lifespan creates the database at the current migration revision and seeds the plant catalog. The SQLite file is `backend/garden.db`. After pulling changes that add a migration, stop the server, run `alembic upgrade head` from `backend/` (it reads `DATABASE_URL` from `.env`), and start it again.

`requirements-dev.txt` includes `requirements.txt` and adds the test tools (pytest, pytest-asyncio) and pip-audit. Developers and CI install `requirements-dev.txt`; it is not installed on the Pi (Section 12 installs only from `requirements.txt`).

### 3 — Frontend

In a second terminal, from `garden-dashboard/`:

```bash
cd frontend
npm install
npm run dev     # Vite dev server on http://localhost:5173
```

`vite.config.ts` proxies `/api/*` → `http://localhost:8000/*` (stripping the `/api` prefix). To point the proxy elsewhere, set the `API_PROXY_TARGET` environment variable in the shell (see `frontend/.env.example`); the e2e suite uses it for its throwaway backend. Open `http://localhost:5173` in a browser.

### 4 — Running the test suite

From `garden-dashboard/`:

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt   # test tools are not in requirements.txt (already installed by step 1)
pytest          # all 831 tests; no .env required
```

```bash
cd ../frontend
npm test            # all 308 tests once
npm run test:watch  # re-run on change
npm run lint        # ESLint (0 errors)
```

### Development vs production behaviour differences

| Behaviour | `ENV=development` | `ENV=production` |
|-----------|------------------|-----------------|
| TLS required | No | Yes: the app's own cert files, or `TLS_TERMINATED_BY_PROXY=true` behind Caddy (hard startup failure otherwise) |
| `/docs` and `/redoc` | Available | Disabled |
| `/test-crash` endpoint | Available | Absent |

---

## 12. Deployment

The intended target is a Raspberry Pi running Debian 13 (64-bit ARM, Python 3.13), reached over [Tailscale](https://tailscale.com). Three services run on it:

- **tailscaled** puts the Pi on your tailnet and issues an HTTPS certificate for its `*.ts.net` name.
- **Caddy** listens on port 443, terminates HTTPS with that certificate, serves the built frontend from `/opt/garden-dashboard/frontend/dist`, and forwards `/api/*` to the backend with the `/api` prefix removed (`backend/deploy/Caddyfile`).
- **garden** (`backend/deploy/garden.service`) runs uvicorn as the `garden` user on `127.0.0.1:8000` only, over plain HTTP. The backend serves only the JSON API, never the frontend, and does not handle TLS itself.

The browser sees a single origin, `https://garden.TAILNET.ts.net` (replace it with your machine's name throughout). This setup has been written and checked on macOS (unit tests, a local uvicorn run, the frontend build) but has **not yet been run on a Pi**; see [Known Limitations](#13-known-limitations--future-work).

`pi` in the commands below stands for your own login user on the Pi. Replace it if your account has a different name.

### 1 — Prepare the Pi

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git python3 python3-venv python3-pip curl

# Node.js 24 LTS (frontend build; Vite 8 / Vitest 4 / React Router 7 need >= 20.19)
curl -fsSL https://deb.nodesource.com/setup_24.x | sudo -E bash -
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
git clone https://github.com/samsechman/garden-dashboard.git /opt/garden-dashboard
cd /opt/garden-dashboard/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4 — Tailscale

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up        # opens a login URL; sign in to add the Pi to your tailnet
```

In the Tailscale admin console, under **DNS**, enable **MagicDNS** and **HTTPS Certificates**. Then note the Pi's full name; it is the site address for Caddy:

```bash
tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))'
# e.g. garden.TAILNET.ts.net
```

### 5 — Let Caddy read Tailscale certificates

Caddy fetches the certificate for a `*.ts.net` name from the local tailscaled, which only hands certificates to root unless told otherwise:

```bash
echo 'TS_PERMIT_CERT_UID=caddy' | sudo tee -a /etc/default/tailscaled
sudo systemctl restart tailscaled
```

### 6 — Install and configure Caddy

```bash
sudo apt install -y caddy     # creates the caddy user and caddy.service

sudo cp /opt/garden-dashboard/backend/deploy/Caddyfile /etc/caddy/Caddyfile
# Put your machine's name (from step 4) in place of the placeholder:
sudo sed -i 's/garden\.TAILNET\.ts\.net/YOUR-NAME.YOUR-TAILNET.ts.net/' /etc/caddy/Caddyfile
```

The Caddyfile serves `/opt/garden-dashboard/frontend/dist` as static files, forwards `/api/*` to `127.0.0.1:8000` with the prefix removed, compresses responses with gzip, and sets the backend's security headers on the static files, with the CSP extended to allow the weather icons (see [Security headers](#security-headers-every-response)). apt started Caddy with its default page; it loads this file when it is restarted in step 9.

### 7 — Configure `.env` for production

```bash
cd /opt/garden-dashboard/backend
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
TLS_TERMINATED_BY_PROXY=true
SSL_CERTFILE=
SSL_KEYFILE=
ALLOWED_ORIGINS=
DATABASE_URL=sqlite:////opt/garden-dashboard/backend/garden.db
LOG_FILE=/opt/garden-dashboard/backend/logs/garden.log
```

- `TLS_TERMINATED_BY_PROXY=true` lets `ENV=production` start without certificate files, since Caddy holds the certificate. Production behavior is otherwise unchanged: session cookies are still `Secure` and `SameSite=Strict`, HSTS is still sent, and `/docs` is still off.
- `ALLOWED_ORIGINS` stays **empty**. The page and the API share one origin, and same-origin requests don't use CORS, so no origin needs to be listed. Leaving it empty means no other site gets CORS access to the API.

### 8 — Build the frontend

```bash
cd /opt/garden-dashboard/frontend
npm install
npm run build   # outputs to /opt/garden-dashboard/frontend/dist/
```

The build must end up in `/opt/garden-dashboard/frontend/dist`, the `root` in the Caddyfile: `index.html`, `favicon.svg` and `assets/` (the hashed JS and CSS bundles and the self-hosted Manrope fonts). Build it on the Pi as `pi`, as above. The files must be readable by the `caddy` user; with the default umask they are. Check with:

```bash
sudo -u caddy test -r /opt/garden-dashboard/frontend/dist/index.html && echo readable
```

Because the app uses `HashRouter`, every page lives under the root document (`/#/garden`, `/#/settings`, …): Caddy only needs to serve `index.html` and the static assets at the root, and no "fall back to `index.html` for unknown paths" rule is required.

### 9 — Install the services and start them in order

Start order: tailscaled (already running since step 4) → garden → Caddy.

```bash
# 1. The backend
sudo cp /opt/garden-dashboard/backend/deploy/garden.service \
        /etc/systemd/system/garden.service
sudo systemctl daemon-reload
sudo systemctl enable --now garden
sudo systemctl status garden

# 2. Caddy (apt already enabled and started it with the default config)
sudo systemctl restart caddy
sudo systemctl status caddy
```

For the daily backup timer, see [Backup & Restore](#backup--restore).

On its first start the service creates `garden.db` (owned by `garden`) at the current migration revision and seeds the plant catalog; `sudo -u garden .venv/bin/alembic current` in `backend/` then shows `… (head)`. Later schema changes are applied only by the update steps (step 11).

The service unit runs uvicorn as the `garden` user, bound to `127.0.0.1:8000` with `--proxy-headers --forwarded-allow-ips=127.0.0.1`, so rate limiting and the login logs see the client address Caddy reports, not `127.0.0.1`. It needs no capabilities and makes the filesystem read-only except `/opt/garden-dashboard/backend` (see [systemd service hardening](#systemd-service-hardening)). Logs go to the systemd journal (`journalctl -u garden -f`) and to the rotating file at `LOG_FILE`.

### 10 — First checks

On the Pi:

- [ ] `curl -s http://127.0.0.1:8000/health` returns `{"status":"ok"}`.
- [ ] `journalctl -u caddy -n 50` shows the certificate for your `*.ts.net` name obtained, with no permission errors from tailscaled (if there are, recheck step 5).

From another device on the tailnet:

- [ ] `https://garden.TAILNET.ts.net` opens with a valid certificate (no browser warning).
- [ ] `curl https://garden.TAILNET.ts.net/api/health` returns `{"status":"ok"}`.
- [ ] Register or log in. In the browser's developer tools, the `access_token` and `csrf_token` cookies are `Secure` and `SameSite=Strict`, and `access_token` is `HttpOnly`.
- [ ] The browser console shows **no Content-Security-Policy errors** on the login page, the dashboard, the garden pages and settings. With a weather key configured, the weather icons load.
- [ ] The response headers for `/` and for `/api/auth/me` both include `Strict-Transport-Security` and `Content-Security-Policy`.
- [ ] After one failed login, `/opt/garden-dashboard/backend/logs/garden.log` shows the device's Tailscale address (`100.x.y.z`), not `127.0.0.1`.

### 11 — Updating

`git pull`, `pip install` and `npm run build` run as `pi` (group write access covers them). The backup and the migration run as `garden`, because `.env` is readable only by `garden` and the service created `garden.db`. Restarting the service always needs `sudo`.

```bash
cd /opt/garden-dashboard/backend
sudo -u garden .venv/bin/python backup_db.py         # 1. back up the database and .env
cd /opt/garden-dashboard && git pull                 # 2. get the new code
cd backend && .venv/bin/pip install -r requirements.txt
sudo systemctl stop garden
sudo -u garden .venv/bin/alembic upgrade head        # 3. apply new migrations (no-op if none)
cd ../frontend && npm install && npm run build
sudo systemctl start garden                          # 4. restart
```

Caddy serves the new `dist/` files as soon as the build finishes; it needs a reload only when `/etc/caddy/Caddyfile` changes (`sudo systemctl reload caddy`).

The app never migrates the database by itself. If it starts on a database that is behind, it refuses to start and logs "Database is at revision …, older than this code's revision … Refusing to start."; run steps 1 and 3. If the error says the revision "is not in this code's migration chain", the database was upgraded by newer or different code: `alembic upgrade head` will not help; check out the matching code or restore a backup. `sudo -u garden .venv/bin/alembic current` shows the revision (`… (head)` when up to date). If `alembic upgrade head` fails, restore the backup from step 1 (below) and check out the previous code.

The first update of an install created before migrations were stamped is the exception: its database has no `alembic_version` row, so step 3 fails. Restart the service first, without step 3: startup records head if the database matches the current models, or logs an error if it does not (see Section 6, *Databases without a migration version*). The service must already be running the new code when you do this.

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

Run as `garden`, like the update steps: the script reads and rewrites `.env`, which is readable only by `garden`.

```bash
cd /opt/garden-dashboard/backend
sudo -u garden .venv/bin/python rotate_keys.py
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
# pin the new version by hand: requirements.txt for runtime packages,
# requirements-dev.txt for test/dev tools (do not `pip freeze` over either file)
pytest                          # verify nothing broke (needs requirements-dev.txt)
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

Run as `garden`, like the update steps: `.env` is readable only by `garden`, and the service owns `garden.db`.

```bash
cd /opt/garden-dashboard/backend
sudo -u garden .venv/bin/python backup_db.py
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
   sudo chown garden:garden /opt/garden-dashboard/backend/garden.db /opt/garden-dashboard/backend/.env
   chmod 600 /opt/garden-dashboard/backend/.env
   ```

4. **Bring the schema up to date** (a backup taken before an update is at an older revision; a no-op otherwise):
   ```bash
   cd /opt/garden-dashboard/backend
   sudo -u garden .venv/bin/alembic upgrade head
   ```

5. **Restart the service:**
   ```bash
   sudo systemctl start garden
   ```

6. **Verify:**
   ```bash
   curl https://garden.TAILNET.ts.net/api/health   # should return {"status":"ok"}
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

**CI is configured but has not yet run.** The workflow at `.github/workflows/ci.yml` pins Python (`.python-version`, 3.11) and Node (`.nvmrc`, 24) and has four jobs: backend (pytest), frontend (ESLint, build, Vitest), e2e (Playwright) and audit (pip-audit, npm audit); Dependabot is configured in `.github/dependabot.yml`. At the time of writing neither had run on GitHub: the repository had not been pushed, and the workflow triggers on `main` while the local branch is `master`. Until a run passes, the suites have only been run by hand (on macOS with Python 3.14).

**The production setup has not been run on a Pi.** Section 12 describes Caddy (HTTPS with a Tailscale certificate, `frontend/dist`, `/api/*` → `127.0.0.1:8000`) in front of the backend, with `backend/deploy/Caddyfile` and the hardened systemd units. What was checked, on macOS only: the config and startup checks, the production app's Secure cookies and HSTS with `TLS_TERMINATED_BY_PROXY=true`, uvicorn's handling of `X-Forwarded-For` from `127.0.0.1`, and the CSP against the frontend build. Not yet run: Caddy itself (including `caddy validate`), the Tailscale certificate, the systemd units (`systemd-analyze verify`, `ProtectSystem=strict` with real writes), and the e2e suite through the proxy.

**Partial frontend test coverage.** 308 Vitest tests pass across 26 files. Covered: the `geometry`, `resize`, `editBox`, `dates`, and `moisture` helpers in `src/lib/`, the `useAsync`, `useMoveGesture` and `useResizeGesture` hooks, `App.tsx` routing and auth gating (with the pages stubbed), `AppShell`, `DashboardPage`, `SettingsPage`, `GardenPage` (with `BedCard` stubbed), the `LoginPage`, `RegisterPage`, `RainfallLogForm`, and `MoistureWidget` components, and the `GardenMapPage` / `BedCard` flows plus their `bed/` and `map/` panels and forms. Not covered: `FertilizerLogPanel`, the `src/api/` layer, and `WeatherWidget` beyond its alert text. The canvas tests drive interact.js through a fake, so real pointer handling (drag threshold, event deltas) is only checked by hand.

**Frontend architecture debt.** The canvases' JSX lives in `bed/` and `map/`, and drag-to-move, corner resize and the edit box are shared (`useMoveGesture`, `useResizeGesture`, `editReducer`), but `GardenMapPage.tsx` (~570 lines) and `BedCard.tsx` (~510) still hold the rest of their state and handlers. Data fetching has no shared cache, so the bed list, plant catalog, and weather are re-fetched independently by each page that needs them. `WeatherWidget` still has its own local `fmtDate()` (noon-UTC parse, includes the weekday, so it differs from the `src/lib/dates.ts` formatters), `fmtTemp()`, and `OWM_ICON()` helpers.

**Sensor support is manual only.** The `MoistureSensor` ABC is in place but only `ManualSensor` is implemented. Integrating a hardware sensor (e.g. Xiaomi Mi Flora BLE) requires implementing the ABC and calling `set_sensor()` at startup.

**OWM One Call 3.0 requires a paid subscription.** The free OWM tier does not include One Call 3.0. Users need a paid OWM subscription for weather features to work.

### Known issues and backlog

- Map drag-to-move doesn't round to 2 decimals (`BedCard` drags do).
- A `BedCard` plant drag with an invalid staged edit box saves from the plant's saved position, while a map drag with an invalid box does nothing; the two canvases behave differently.
- `MoistureCell` (dashboard) and `MoistureWidget` (garden page) are near-duplicate components.
- Cosmetic inconsistencies: the map's error banner has no dismiss button (`BedCard`'s does); the map's container delete calls `window.confirm` while `BedCard`'s bed delete calls bare `confirm`; the add-flow chooser's Cancel has no `disabled` state.
- `justDraggedRef`'s timeout isn't cleared on unmount.
- `GardenPage`, `GardenMapPage` and `FertilizerLogPanel` still hand-roll their loading; moving them to `useAsync` would first need a `setData` on the hook. `FertilizerLogPanel`'s load error can't be retried.
- No retry after a failed load anywhere (dashboard, settings, garden pages, moisture). Every load failure shows one fixed message.
- `GardenPage`: one bed's placements failing to load fails the whole garden load (`Promise.all`).
- The dashboard's refresh note uses the red `msg-error` class with `role="status"`.
- The text "✕" is still the content of `BedCard`'s error-dismiss button and `FertilizerLogPanel`'s delete button; replace it with an inline SVG icon (`aria-hidden`) per the Conventions.
- `FertilizerLogPanel`'s "Delete this log entry" button doesn't name the entry it acts on.
- `MoistureCell` edge case: if the server's moisture is `null` both before and after logging, the logged value stays shown until a non-null reading arrives.
- `SettingsForm` keeps an unneeded `data?.has_api_key` optional chain.
- `GardenPage` hides `WeatherWidget` after a failed load; the dashboard doesn't.
- Real-browser behavior is unverified for number inputs while typing `-`, and for blur on Escape/Enter during a bed rename.
- End-to-end coverage is a 3-test Playwright smoke suite (`npm run e2e`: Today screen, mouse drag of a bed on the Garden Map, logging moisture on the dashboard). Unit tests fake interact.js, and a real-pointer bug did ship once (a click after a mouse drag deselected the shape; now fixed and pinned by unit tests and the map-drag e2e spec). Other real-pointer flows are not covered end to end: resize handles, dragging a plant inside a bed card, and touch input.
- The production setup (Caddy + Tailscale + the hardened systemd units, Section 12) is documented but has not been run on a Pi.
- Recommendations are computed on each request, so they can't be marked done or snoozed. A real to-do feature would need backend persistence.
- Rainfall is logged by hand only. Observed rainfall isn't pulled from the weather service (the forecast's rain amount and chance are used only to predict rain); fetching observed rainfall automatically, with the manual form as an override, isn't implemented.
- The Today screen's "N things for the garden" counts every per-plant recommendation, so one need shared by several plants is counted several times.
- Map: when a drag would overlap another shape, the shape just stops following the pointer, with no visual cue why.
- The selected-shape outline has low contrast against the light fills, and plant labels can overflow small plants and get clipped.
- The moisture "Cancel" button names have no test, and `LeafIcon` always uses the class name `app-title-icon` (it is used in the app header and on the login and register screens).
- The nav label is "Map" while the page title is "Garden Map"; the canvases sit left-aligned inside their cards.
- Dark theme only. The token layer would make a light theme possible.
- The dashboard's "Edit layout" button sets `style={{ fontSize: '.875rem' }}` inline (`DashboardPage.tsx`) instead of using a class with the type-scale tokens.

### Potential future work

- **Frontend refactor (remaining)** — regroup the widest presentational props (`MapCanvas`, `ContainerEditPanel`, `AddContainerForm`); move the remaining fetch-on-mount components onto `useAsync` (after adding a `setData`); extend Vitest coverage to the untested components and the API layer
- **Run the production setup on the Pi** — follow Section 12 on the Pi, run `caddy validate` and `systemd-analyze verify`, the first-check list, the backup timer under `ProtectSystem=strict`, and the e2e suite through Caddy
- **First CI run** — push the repository and get `.github/workflows/ci.yml` (backend, frontend, e2e and audit jobs) passing on GitHub, which also exercises Python 3.11; the workflow and Dependabot config exist but had not yet run at the time of writing
- Sensor hardware integration (BLE polling loop, background task)
- Push notifications for high-priority recommendations (e.g. frost alert)
- A full initial migration, so that `alembic upgrade head` can also build a database from nothing (today the app creates a new database and stamps it)
- Multi-user household support with shared beds (currently each user's beds are fully isolated)

---

## 14. License

Released under the MIT License. See [`LICENSE`](LICENSE).
