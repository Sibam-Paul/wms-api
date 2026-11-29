# GridFlow WMS — API (Django REST Framework)

Backend REST API for the GridFlow Warehouse Management System.

- **UI Repository & Primary Documentation:** [wms-ui](https://github.com/Sibam-Paul/wms-ui) (see `README.md`, `DESIGN.md`, and `AI_USAGE.md` at the UI repo root)
- **Hosted API:** `<https://wms-api-md1m.onrender.com>` (Health check: `https://wms-api-md1m.onrender.com/health/`)

## Supported Runtime

- **Python:** 3.12 – 3.14 (developed and verified locally on **Python 3.14.8**; deployed on Render using **Python 3.13.3**)

## Local Setup & Execution

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Export demo credentials and run migrations + idempotent seeding:

```bash
export SQLITE_PATH=/tmp/wms_local.sqlite3
export EVAL_ADMIN_USERNAME=eval_admin
export EVAL_ADMIN_PASSWORD=replace-with-local-admin-pass
export EVAL_AUDITOR_USERNAME=eval_auditor
export EVAL_AUDITOR_PASSWORD=replace-with-local-auditor-pass
export EVAL_TECHNICIAN_USERNAME=eval_tech
export EVAL_TECHNICIAN_PASSWORD=replace-with-local-tech-pass

python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```
### Verify readiness(public, no authentication required): 
```
curl -i http://127.0.0.1:8000/health/
```

## Automated Evaluation Harness (evaluation.json)

`evaluation.json` configures `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, setup_commands (`python manage.py seed_demo`), and `ready_path` (`/health/`).

`seed_demo` is idempotent:

- Upserts the 25 grid locations (`A1`–`E5`) and shuttle `SH-01` via `get_or_create`.

- Upserts the three `EVAL_*` demo users via `update_or_create` without modifying non-demo accounts.

- Seeds 8 starter pallets only if the `Pallet` table is empty, so repeated runs never duplicate or wipe active warehouse state.

- Seeds 6 deterministic end-of-day occupancy snapshots (`T-6` to `T-1``) via `get_or_create`.

## Environment Variables

See `.env.example` for all supported variables. Database resolution order in `config/settings.py`:

1. `SQLITE_PATH` (local automated evaluation)

2. `DATABASE_URL` (hosted PostgreSQL with SSL)

3. Default `db.sqlite3` at repository root


## Local vs. Hosted Differences

- **Database**: Local evaluation runs on SQLite (`SQLITE_PATH`). Hosted production runs on managed Neon PostgreSQL (`DATABASE_URL`) with SSL enabled so state survives container restarts and cold starts.

- **Server**: Local runs Django's development server (`--noreload`); hosted runs `gunicorn config.wsgi:application --workers 2 with DJANGO_DEBUG=False`.

- **Cold Starts**: Render's free web service spins down after inactivity; the first request after idle takes ~30–50 seconds to wake.

## Running Backend Tests
```bash
python manage.py test
```