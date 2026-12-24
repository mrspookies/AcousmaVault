# SoundSnap

A local sound library catalog and approval ledger backend for indie game audio workflows.

## Setup

1. Create a virtual environment and install requirements
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your values
   ```powershell
   Copy-Item .env.example .env
   # Edit .env with your actual values
   ```
3. Run the app using `flask run`
   ```powershell
   $env:FLASK_APP = "app"
   flask run
   ```

## Docker Compose (Postgres)

Run SoundSnap + a Postgres 16 database in Docker. Local (non-Docker) development keeps using SQLite via `DATABASE_URL` in `.env`; inside Compose, the `web` service overrides `DATABASE_URL` to point at the `db` service (`postgresql+psycopg2://...@db:5432/...`).

### Prerequisites

- Docker Desktop with Docker Compose (Docker Engine 20+ / Compose v2)
- Windows PowerShell with `curl.exe` (ships with Windows 10/11)

### Setup

```powershell
git clone <repo-url> SoundSnap
cd SoundSnap
Copy-Item .env.example .env
# Edit .env and fill in real values for:
#   JWT_SECRET, INTERNAL_SERVICE_TOKEN, POSTGRES_PASSWORD
#   DATABASE_URL (SQLite is fine for local runs, e.g. sqlite:///dev.db)
#   POSTGRES_USER, POSTGRES_DB (defaults: soundsnap)
```

`.env` is git-ignored — never commit real secrets. `.env.example` lists every required variable with empty/placeholder values.

### Run with Compose

```powershell
docker compose up -d --build
docker compose exec web flask --app "app:create_app()" db upgrade
```

`web` waits for the `db` healthcheck (`pg_isready`) before starting. The Postgres data lives on the named volume `db_data`, so it survives `docker compose down` / `up` (only `docker compose down -v` wipes it). Run `db upgrade` once per fresh volume, and again whenever new migrations are added. After pulling code changes, rerun `docker compose up -d --build`.

### Verify

```powershell
docker ps
curl.exe http://localhost:8000/health
# -> {"status":"healthy"}
```

Basic API smoke flow (PowerShell):

```powershell
# 1. Register a user
'{ "username": "alice", "password": "password123" }' | Set-Content payload.json
curl.exe -s -X POST http://localhost:8000/register -H "Content-Type: application/json" -d @payload.json

# 2. Log in and capture the JWT
$login = curl.exe -s -X POST http://localhost:8000/login -H "Content-Type: application/json" -d @payload.json
$token = ($login | ConvertFrom-Json).token

# 3. Create an asset (server stamps owner_id from the token)
'{ "title": "Footstep Grass 01", "relative_path": "samples/footstep_grass_01.wav", "file_hash": "abc123def456", "file_format": "wav" }' | Set-Content asset.json
curl.exe -s -X POST http://localhost:8000/assets -H "Content-Type: application/json" -H "Authorization: Bearer $token" -d @asset.json

# 4. List your assets
curl.exe -s http://localhost:8000/assets -H "Authorization: Bearer $token"
```

Remove `payload.json` / `asset.json` afterwards if desired. Stop the stack with `docker compose down` (data stays on `db_data`).

## Environment variables

Create a `.env` file from `.env.example` before running the app.

| Variable | Purpose | Required | Default |
|----------|---------|----------|---------|
| `JWT_SECRET` | Secret key for signing JWTs (authentication tokens) | No | `dev-secret-must-change` (not safe for production) |
| `INTERNAL_SERVICE_TOKEN` | Token for validating internal API requests between services | No | `dev-internal-token` (replace in production) |
| `DATABASE_URL` | SQLAlchemy connection string for the sound assets database | No | `sqlite:///dev.db` (dev) or `sqlite:///prod.db` (prod) |
| `FLASK_ENV` | Selects which Flask environment to activate | No | Not set by default; typically `development` for local use |
| `TEST_DATABASE_URL` | Override for test database URL during pytest runs | No | `sqlite:///:memory:` |
| `POSTGRES_USER` | Postgres user created by the Compose `db` service | Yes (Compose) | `soundsnap` in `.env.example` |
| `POSTGRES_PASSWORD` | Postgres password for the Compose `db` service | Yes (Compose) | empty — must be filled in |
| `POSTGRES_DB` | Postgres database name created by the Compose `db` service | Yes (Compose) | `soundsnap` in `.env.example` |

## Migrations

1. Initialize migrations (only needed once for a fresh clone):
   ```powershell
   flask db init
   ```
2. Create a migration:
   ```powershell
   flask db migrate -m "Describe your changes"
   ```
3. Apply the migration to your database:
   ```powershell
   flask db upgrade
   ```