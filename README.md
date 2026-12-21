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

## Environment variables

Create a `.env` file from `.env.example` before running the app.

| Variable | Purpose | Required | Default |
|----------|---------|----------|---------|
| `JWT_SECRET` | Secret key for signing JWTs (authentication tokens) | No | `dev-secret-must-change` (not safe for production) |
| `INTERNAL_SERVICE_TOKEN` | Token for validating internal API requests between services | No | `dev-internal-token` (replace in production) |
| `DATABASE_URL` | SQLAlchemy connection string for the sound assets database | No | `sqlite:///dev.db` (dev) or `sqlite:///prod.db` (prod) |
| `FLASK_ENV` | Selects which Flask environment to activate | No | Not set by default; typically `development` for local use |
| `TEST_DATABASE_URL` | Override for test database URL during pytest runs | No | `sqlite:///:memory:` |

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