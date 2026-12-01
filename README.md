# GridFlow WMS — Backend API (`wms-api`)

Django REST Framework API for the GridFlow 5×5 Warehouse Management System.

- **UI Repository & Primary Documentation:** https://github.com/Sibam-Paul/wms-ui
- **Architecture & Design Decisions:** https://github.com/Sibam-Paul/wms-ui/blob/main/DESIGN.md
- **Hosted API Base URL:** https://wms-api-md1m.onrender.com
- **Hosted Health Endpoint:** https://wms-api-md1m.onrender.com/health/

## Supported Runtime

- **Python:** `3.12 – 3.14`
  - Developed and verified locally on **Python 3.14.8**
  - Deployed on Render using **Python 3.13.3**

## Local Setup & Execution

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### Database Migration & Idempotent Seeding

Export disposable demo credentials in the terminal of the repo (or place them in an uncommitted `.env` file) and run migrations plus `seed_demo`:

```bash
export SQLITE_PATH=/tmp/wms_eval.sqlite3
export EVAL_ADMIN_USERNAME=demo_admin
export EVAL_ADMIN_PASSWORD="<disposable-admin-password>"
export EVAL_AUDITOR_USERNAME=demo_auditor
export EVAL_AUDITOR_PASSWORD="<disposable-auditor-password>"
export EVAL_TECHNICIAN_USERNAME=demo_technician
export EVAL_TECHNICIAN_PASSWORD="<disposable-technician-password>"

python manage.py migrate --noinput
python manage.py seed_demo
```

**Idempotency guarantees of `seed_demo`:**
- Uses `get_or_create` for all 25 grid locations (`A1`–`E5`), shuttle `SH-01`, and 6 days (`T-6` to `T-1`) of historical occupancy snapshots.
- Uses `update_or_create` for the three `EVAL_*` demo users, updating roles/passwords without touching non-demo accounts.
- Seeds the 8 starter pallets **only when the `Pallet` table is empty**, so re-running `seed_demo` never duplicates pallets or overwrites live warehouse changes.

### Start the Local Server

```bash
python manage.py runserver 127.0.0.1:8000 --noreload
```

Readiness probe (public, no authentication required): `GET /health/` returns `200 OK` with `{"status": "ok"}`.

## Automated Evaluation Configuration (`evaluation.json`)

`evaluation.json` at the repository root configures:
- `DJANGO_ALLOWED_HOSTS`: `127.0.0.1,localhost`
- `CORS_ALLOWED_ORIGINS` / `CSRF_TRUSTED_ORIGINS`: `{ui_url}`
- `setup_commands`: `["python manage.py seed_demo"]`
- `ready_path`: `"/health/"`

```text
wms-api/
├── accounts/
│   ├── migrations/
│   │   ├── __init__.py
│   │   └── 0001_initial.py
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── models.py
│   ├── permissions.py
│   ├── serializers.py
│   ├── tests.py
│   ├── urls.py
│   └── views.py
├── config/
│   ├── __init__.py
│   ├── asgi.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── warehouse/
│   ├── management/
│   │   ├── __init__.py
│   │   └── commands/
│   │       ├── __init__.py
│   │       └── seed_demo.py
│   ├── migrations/
│   │   ├── __init__.py
│   │   └── 0001_initial.py
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── models.py
│   ├── serializers.py
│   ├── services.py
│   ├── tests.py
│   ├── urls.py
│   └── views.py
├── .env.example
├── .gitignore
├── evaluation.json
├── manage.py
├── README.md
└── requirements.txt
```

## Environment Variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `SQLITE_PATH` | Local eval | Path to SQLite database file (highest DB priority). |
| `DATABASE_URL` | Hosted | PostgreSQL connection string (`sslmode=require`). |
| `DJANGO_SECRET_KEY` | Hosted | Django cryptographic secret key. |
| `DJANGO_DEBUG` | Optional | `True` locally; set `False` in production. |
| `DJANGO_ALLOWED_HOSTS` | Hosted/Eval | Comma-separated allowed hostnames. |
| `CORS_ALLOWED_ORIGINS` | Hosted/Eval | Comma-separated allowed frontend origins. |
| `CSRF_TRUSTED_ORIGINS` | Hosted/Eval | Comma-separated trusted origins. |
| `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD` | Seeding | Admin demo account credentials. |
| `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD` | Seeding | Auditor demo account credentials. |
| `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD` | Seeding | Technician demo account credentials. |

## Local vs. Hosted Operation Differences

| Dimension | Local Evaluation | Hosted Deployment |
| --- | --- | --- |
| **Database** | SQLite via `SQLITE_PATH` | Managed Neon PostgreSQL via `DATABASE_URL` (SSL required) |
| **Server** | `manage.py runserver --noreload` | Gunicorn (`2` workers) on Render Free Web Service |
| **Concurrency Locking** | SQLite database-level write lock + `UniqueConstraint` / `OneToOneField` | PostgreSQL row-level locks (`SELECT ... FOR UPDATE`) + constraints |
| **Availability** | Always local | Render free tier sleeps after inactivity (~30–60s cold start on first request) |

## API Endpoints Overview

- `GET /health/` — Public DB-checked health probe
- `POST /api/auth/login/` — Obtain JWT access/refresh tokens + user profile
- `POST /api/auth/refresh/` — Refresh JWT access token
- `GET /api/auth/me/` — Current authenticated user profile
- `GET /api/warehouse/map/` — Full 5×5 grid (`A1`–`E5`), active pallets, summary counts
- `POST /api/warehouse/load/` — Load pallet via A1 to free bay (**Technician, Admin**)
- `POST /api/warehouse/unload/` — Return pallet to A1 and remove from stock (**Technician, Admin**)
- `GET /api/shuttle/` — Shuttle identifier, status, battery percentage (**All roles**)
- `GET /api/dashboard/auditor/` — Live KPIs, 7-day history series, active pallets, movement log (**Auditor, Admin**)
- `GET/POST /api/users/`, `PATCH/DELETE /api/users/{id}/`, `POST /api/users/{id}/reset-password/` — User management (**Admin**)

## Backend Test Suite

```bash
python manage.py test
```

Verified result: **6 tests passing** covering public `/health/`, role-based access enforcement across all three roles, atomic load/inspect/unload workflow, warehouse safeguards (`A1` rejection, occupied-bay `409`, empty-bay `409`), Auditor dashboard live-today alignment, and Admin user lifecycle with immediate JWT revocation.
