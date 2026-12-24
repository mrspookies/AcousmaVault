# Project SoundSnap — BE106 Backend

## Core resources & models
- **users** table: `id` (PK), `username` (UNIQUE), `password_hash`, `role` (default `'user'`), `created_at`
- **sound_assets** table: `sound_asset` (singular table name), 17 columns — full list in the schema verification section below
- `User` model: `id`(PK), `username`(UNIQUE), `password_hash`, `role`(String(32), default `'user'`, server_default `'user'`), `created_at`
- `SoundAsset` model (`app/models.py`, `__tablename__ = 'sound_asset'`): `id`(PK), `owner_id`(FK→`user.id`, NOT NULL), `title`(String 200, NOT NULL), `pack_name`(String 120), `relative_path`(String 500, NOT NULL), `file_hash`(String 64, NOT NULL), `file_format`(String 16, NOT NULL), `duration_ms`(int), `sample_rate`(int), `tags`(String 500), `origin_type`(String 32, NOT NULL, ORM default `'human'`), `license_note`(String 255), `status`(String 32, NOT NULL, ORM default `'draft'`), `locked_by`(String 64), `locked_at`(DateTime), `created_at`(DateTime), `updated_at`(DateTime, ORM onupdate)
- ORM relationships (Python-side only, no migration needed): `User.sound_assets = db.relationship('SoundAsset', back_populates='owner')` ↔ `SoundAsset.owner = db.relationship('User', back_populates='sound_assets')`, wired to the existing `owner_id` FK
- Migrations: `7bc0671f50d8` (initial User + SoundAsset) → `31fd54927ee3` (Add role column to user; batch_alter_table add `role` NOT NULL server_default `'user'`)

## SoundAsset schema verification (model ↔ migration ↔ live DB)
- Model: `app/models.py` → table `sound_asset`; migration `7bc0671f50d8` `upgrade()` creates `user` then `sound_asset`; live DB: `instance/dev.db`
- Model/migration agreement: table name `sound_asset`, PK `id`, `owner_id` Integer NOT NULL with `ForeignKeyConstraint(['owner_id'], ['user.id'])`, every column name/type/nullable flag matches
- Required at DB level (NOT NULL): `id` (PK), `owner_id`, `title`, `relative_path`, `file_hash`, `file_format`, `origin_type`, `status`
- Nullable: `pack_name`, `duration_ms`, `sample_rate`, `tags`, `license_note`, `locked_by`, `locked_at`, `created_at`, `updated_at`
- `origin_type`/`status` have no `server_default` (ORM-side defaults only)
- Live schema checked with `sqlite3 instance/dev.db ".schema sound_asset"`; `PRAGMA foreign_key_list(sound_asset)` → `user | owner_id | id`; `PRAGMA table_info(sound_asset)` confirmed the NOT NULL flags above
- Caveat: SQLite `PRAGMA foreign_keys` is per-connection and off by default (CLI connection showed `0`), so the declared FK is not enforced unless enabled on app connections (e.g., a SQLAlchemy connect event listener)

## Ownership & authorization model
- `owner_id` is the persisted DB fact (integer column + FK constraint to `user.id`) — the authoritative ownership link used by queries and checks
- `SoundAsset.owner` / `User.sound_assets` are ORM navigation only (no schema change); setting `owner=user` fills `owner_id` on flush
- Future authorization: caller identity comes from the verified JWT (`g.user_id`), never from client-supplied owner ids; asset read/update/delete must be scoped by `owner_id == g.user_id` (or reject when `asset.owner_id != g.user_id`)
- Enforced now in the SoundAsset routes (`owner_id` scoping + 403 for non-owners); SQLite FK enforcement itself is still off unless `PRAGMA foreign_keys=ON` is enabled per connection
- Trust boundary: body-supplied `owner_id`/`status`/`origin_type`/`id` are untrusted claims and are ignored; the server stamps `owner_id` from the verified JWT (`g.user_id`) and applies server-controlled defaults, so a client cannot create or reassign assets under another account even if it "promises" the right values

## Error handling contract (app-wide, verified)
- `app/__init__.py`: `ERROR_HANDLERS` maps each status to `(code, message)`; `register_error_handlers(app)` registers handlers with `app.register_error_handler(status_code, handler)` and is called from `create_app()` after `main_bp`
- Mappings: 400 `BAD_REQUEST` "Bad request"; 401 `AUTHENTICATION_ERROR` "Authentication required"; 403 `FORBIDDEN` "Forbidden"; 404 `NOT_FOUND` "Resource not found"; 405 `METHOD_NOT_ALLOWED` "Method not allowed"; 500 `INTERNAL_SERVER_ERROR` "An unexpected error occurred"
- Each handler returns `jsonify({"code": ..., "message": ...}), status_code`; 405 additionally restores the `Allow` header from `error.valid_methods`; 500 logs via `app.logger.error` server-side and never leaks stack traces in the response
- Verified with curl: `GET /does-not-exist` → `404 NOT FOUND` application/json `{"code":"NOT_FOUND","message":"Resource not found"}`; `DELETE /login` → `405 METHOD NOT ALLOWED` application/json `{"code":"METHOD_NOT_ALLOWED","message":"Method not allowed"}` with `Allow: POST, OPTIONS`
- Verified with Flask test client (throwaway routes in a separate script): `abort(400/401/403)` and an unhandled `RuntimeError` → JSON envelopes (500 response body is the generic message; traceback only in server log)
- Explicit route returns (401 from `@jwt_required`, 400 `VALIDATION_ERROR`, 403/404 from `get_owned_asset`, 409 `USERNAME_TAKEN`) still construct their own `jsonify` envelopes, not via the handlers; both paths share the same `{"code", "message"}` shape
- Three-way PATCH contract demo (ormdemo): `PATCH /assets/1` with `[]` → 400 `VALIDATION_ERROR` `"JSON object required"` (validation; token + ownership passed, payload shape rejected); `PATCH /assets/4` (bob's asset) with `{"title":"new_title"}` → 403 `FORBIDDEN` `"not the owner of this asset"` (authorization; identity proven, not owner); `PATCH /assets/99999` → 404 `NOT_FOUND` `"Asset not found"` (lookup; valid identity, no such row); all `Content-Type: application/json` with the standard envelope

## Auth & routes
- **Login route**: `POST /login` in `app/routes/__init__.py` — verifies username/password via `check_password_hash()`, issues a JWT (PyJWT HS256) on success, returns `401 Invalid credentials` on failure
- **Register route**: `POST /register` in same file — validates username (3–32 chars) and password (8–64 chars), hashes with `generate_password_hash()`, returns 201 on success, 400/409 on error
- **Protected routes**: `GET /me/echo` (returns `g.user_id`) and `GET /me` (returns `id`, `username`, `created_at` for `g.user_id`; 404 if user missing), both guarded by `@jwt_required` decorator that reads `Authorization: Bearer …`, decodes with `JWT_SECRET_KEY` + `HS256`, sets `flask.g.user_id`
- **Profile update**: `PATCH /me` (same file, `@jwt_required`) loads user by `g.user_id`, applies only `PROFILE_UPDATABLE_FIELDS = ('username',)` (extra body keys silently ignored), validates username 3–32 chars + uniqueness (400/409), commits, returns same `serialize_profile()` shape as `GET /me`
- `serialize_profile(user)` helper returns `{id, username, created_at}`; `/me` never returns `password_hash`; no token → 401 `AUTHENTICATION_ERROR` "Missing or invalid Authorization header"
- **Verified cross-account isolation (curl)**: token_A (`sub:"1"`, alice) GET/PATCH `/me` only affects id 1; token_B (`sub:"2"`, bob) PATCH with `{"id":1,"username":"alice_hacked"}` ignores `id` and renames only id 2; alice stayed `alice_x`; usernames restored to `alice`/`bob` after test
- Note: `User.query.get()` is legacy in SQLAlchemy 2.x (emits `LegacyAPIWarning`); prefer `db.session.get(User, g.user_id)` on next touch
- **Admin route**: `GET /admin/ping` (same file) — `@jwt_required` token check (401) then DB role check `user.role == 'admin'` loaded via `db.session.get(User, g.user_id)` (403 `FORBIDDEN` "admin role required"); admin gets 200 `{"code":"OK","message":"pong","admin":"<username>"}`; role never read from body/query/headers (verified: admin 200, alice/bob 403, no/tampered token 401, alice + `?role=admin` + `{"role":"admin"}` body still 403)
- **Admin route fresh slice (real curl 2026-12-23)**: anonymous `GET /admin/ping` → 401 `AUTHENTICATION_ERROR` (authentication: no token, identity unproven); alice (non-admin, `role='user'`) `GET /admin/ping` → 403 `FORBIDDEN` "admin role required" (authorization: identity proven, role insufficient); admin (`role='admin'` in DB, id 4) `GET /admin/ping` → 200 `{"admin":"admin","code":"OK","message":"pong"}`; **DB-backed role proof**: same admin JWT reused after demoting `role` to `'user'` in DB → 403 `FORBIDDEN` (role re-read from DB on each request, not cached in token); restoring `role='admin'` → 200 again with the same JWT (no re-login needed); DB state restored to `role='admin'`
- No other auth routes (login, register) are currently guarded; full auth guard is future work

## 401 vs 403 status semantics (verified curl matrix)
- 401 `AUTHENTICATION_ERROR` = token/identity failure, raised by `@jwt_required` (missing header → "Missing or invalid Authorization header"; malformed/bad token `Bearer abc.def.ghi` → "Invalid token"; expired → "Token expired")
- 403 `FORBIDDEN` = identity valid but not allowed: role insufficient (`"admin role required"`) or resource not owned (`"not the owner of this asset"`)
- Terminology: 401 = authentication failure (identity unproven); 403 = authorization failure (identity proven, permission missing)
- Matrix (real curl calls; bad token = `Bearer abc.def.ghi`; valid token = alice `role='user'`):
  - `GET /me/echo`: no token → 401 `AUTHENTICATION_ERROR`; bad token → 401 `AUTHENTICATION_ERROR`; valid non-admin → 200 `{"code":"OK","user_id":1}`
  - `GET /me`: no token → 401; bad token → 401; valid non-admin → 200 profile (`id`, `username`, `created_at`)
  - `PATCH /me` (body `{}`): no token → 401; bad token → 401; valid non-admin → 200 profile (no change)
  - `GET /admin/ping`: no token → 401; bad token → 401; valid non-admin → 403 `FORBIDDEN` "admin role required"
  - `GET/PATCH/DELETE /assets/<id>`: no/bad token → 401 `AUTHENTICATION_ERROR`; valid token but non-owner → 403 `FORBIDDEN` "not the owner of this asset"; missing row → 404 `NOT_FOUND`
- All routes matched the intended contract; no 401/403 mismatches found

## SoundAsset routes (owner-scoped, verified)
- All asset routes use `@jwt_required`; identity comes from `g.user_id` only (never from the request body)
- `POST /assets` (201): requires non-empty strings `title`≤200, `relative_path`≤500, `file_hash`≤64, `file_format`≤16; optional `pack_name`≤120, `tags`≤500, `license_note`≤255, and non-negative ints `duration_ms`/`sample_rate`; server sets `owner_id=g.user_id`, `origin_type='human'`, `status='draft'`; any body `owner_id`/`status`/`origin_type`/`id` is ignored
- `GET /assets` (200): only rows with `owner_id == g.user_id`, ordered by id, paginated via `page`/`per_page` (see List pagination)
- `GET /assets/<id>` (200): 404 `NOT_FOUND` if missing, 403 `FORBIDDEN` "not the owner of this asset" if owned by someone else
- `PATCH /assets/<id>` (200): allowlist `title`/`pack_name`/`tags`/`license_note` (title non-empty); all other keys ignored (incl. `status`, `owner_id`, `locked_by`, `id`); 404/403 same as GET
- `DELETE /assets/<id>` (204): 404/403 same as GET
- Verified curl matrix: no token → 401; alice POST with smuggled `owner_id=2,status=approved,origin_type=ai,id=999` → 201 with `owner_id=1,status=draft,origin_type=human,id=3`; bob POST with smuggled `owner_id=1,...` → 201 with `owner_id=2`; bob GET /assets → `[]`; bob GET/PATCH/DELETE alice's asset → 403; alice PATCH with smuggled fields changed only `title`; missing title / `duration_ms="abc"` → 400 `VALIDATION_ERROR`; nonexistent id → 404; DELETE → 204 then GET → 404 and list empty
- Read-by-ID semantics (verified with `curl.exe -i`): alice `GET /assets/3` → `HTTP/1.1 200 OK` + asset JSON; alice `GET /assets/99999` → `HTTP/1.1 404 NOT FOUND` + `{"code":"NOT_FOUND","message":"Asset not found"}`; alice `GET /assets/4` (bob's row) → `HTTP/1.1 403 FORBIDDEN` + `{"code":"FORBIDDEN","message":"not the owner of this asset"}`
- Rationale: 404 = no row exists, so there is nothing to authorize; 403 = row exists but `owner_id != g.user_id` (authenticated identity lacks permission); both errors use the same JSON envelope (never an HTML error page)
- Update/delete edge cases (verified with `curl.exe -i`, alice): PATCH `license_note` → 200 and fresh GET shows persisted value + bumped `updated_at`; DELETE own `/assets/3` → `204 NO CONTENT` (empty body), then GET → `404 NOT_FOUND` JSON; PATCH and DELETE `/assets/999999` → `404 NOT_FOUND` JSON; PATCH body `[]` → `400` `"JSON object required"`; PATCH `{"title":123}` → `400` `"title must be a string"`; PATCH `{"status":"approved"}` → 200 but `status` stays `"draft"` and `updated_at` unchanged (non-allowlisted keys are ignored, not rejected)
- Full ownership matrix on asset 5 (alice owner, bob non-owner): alice GET/PATCH/DELETE → 200/200/204; bob GET/PATCH/DELETE → all `403 FORBIDDEN` with no asset body and no mutation (alice's follow-up GETs showed identical state, including `updated_at`); after alice's DELETE, GET → `404 NOT_FOUND`
- Happy-path CRUD transcript for alice (real curl, 2026-12-23; token from `POST /login`): `POST /assets` → 201 `{"code":"ASSET_CREATED","message":"asset created","asset":{...}}` (new id 5: `owner_id=1`, `origin_type="human"`, `status="draft"`, optional fields stored); `GET /assets` → 200 `{"code":"OK","assets":[asset 5],"page":1,"per_page":10,"total":1,"pages":1}`; `GET /assets/5` → 200 `{"code":"OK","asset":{...}}`; `PATCH /assets/5` (`title`/`pack_name`/`tags`/`license_note`) → 200 updated asset with bumped `updated_at`; `GET /assets/5` → 200 confirms persisted values; `DELETE /assets/5` → 204 empty body; `GET /assets/5` → 404 `{"code":"NOT_FOUND","message":"Asset not found"}`
- Non-owner focused slice (bob vs alice's new asset 5, real curl 2026-12-23): alice `POST /assets` created `Alice_Protected_Target` (id 5, `owner_id=1`, `pack_name="Alice_Protected_Pack"`, `tags="protected,ownership"`, `license_note="alice_owned_target"`); bob (`<BOB_JWT>`, user id 2) `GET /assets/5`, `PATCH /assets/5` (body `title`/`pack_name`/`status`/`owner_id`), `DELETE /assets/5` → all `403 FORBIDDEN` `{"code":"FORBIDDEN","message":"not the owner of this asset"}`; alice follow-up `GET /assets/5` → 200 unchanged (`title` intact, `owner_id=1`, `status="draft"`, same `updated_at`), `GET /assets` → total 1; all three are authorization rejections (valid identity, ownership check failed), not authentication failures
- Unauthenticated & missing-id edge slice (real curl 2026-12-23): no `Authorization` header on `GET /assets`, `POST /assets` (valid body), `GET /assets/5`, `PATCH /assets/5`, `DELETE /assets/5` → all 401 `AUTHENTICATION_ERROR` `{"code":"AUTHENTICATION_ERROR","message":"Missing or invalid Authorization header"}`; Alice token on `GET /assets/99999`, `PATCH /assets/99999` (valid body), `DELETE /assets/99999` → all 404 `NOT_FOUND` `{"code":"NOT_FOUND","message":"Asset not found"}` (resource-existence lookup failure from `get_owned_asset` after auth succeeds, not authorization); post-checks: asset 5 unchanged (200) and `GET /assets` → total 1 (no ghost create/update/delete)

## List pagination (GET /assets, verified)
- Query params via `request.args`: `page` (default `DEFAULT_PAGE=1`, integer ≥1), `per_page` (default `DEFAULT_PER_PAGE=10`, integer 1–`MAX_PER_PAGE=50`); parsed by `parse_int_query_arg` (int conversion + range check)
- Invalid values → 400 `VALIDATION_ERROR`: `"page must be a positive integer"` / `"per_page must be an integer between 1 and 50"` (covers non-numeric, 0/negative, and >50)
- Query: `filter_by(owner_id=g.user_id)` → `total = query.count()`; `pages = 0 if total == 0 else ceil(total / per_page)`; page rows via `order_by(SoundAsset.id).offset((page - 1) * per_page).limit(per_page)`
- Additive flat shape: `{"code": "OK", "assets": [...], "page": P, "per_page": N, "total": T, "pages": G}` (no `data` wrapper)
- Verified (ormdemo: 2 assets; alice: 0 assets): defaults → page 1, per_page 10, total 2, pages 1 with both assets; `per_page=1&page=1` → asset 1; `per_page=1&page=2` → asset 2 (pages 2); `per_page=1&page=3` → `assets: []`, page 3, pages 2, total 2, still 200; `per_page=50` → 200; `page=0` and `page=abc` → 400 `VALIDATION_ERROR`; `per_page=51` and `per_page=0` → 400 `VALIDATION_ERROR`; alice defaults → `assets: []`, page 1, per_page 10, total 0, pages 0, 200
- Fresh multi-page slice (real curl 2026-12-23; alice = 1 real asset id 5 + 6 temp `PageDemo_*` = total 7): `per_page=3&page=1` → 3 assets (ids 5,6,7) total 7 pages 3; `per_page=3&page=2` → 3 assets (ids 8,9,10) total 7 pages 3; `per_page=3&page=3` → 1 asset (id 11, partial last page) total 7 pages 3; `per_page=3&page=4` (beyond last) → `assets: []`, page 4, pages 3, total 7, still 200; `per_page=50` → all 7 on one page, pages 1; `page=0` → 400 `VALIDATION_ERROR` "page must be a positive integer"; `per_page=51` and `per_page=abc` → 400 `VALIDATION_ERROR` "per_page must be an integer between 1 and 50"; 6 temp assets deleted (204) after, alice list back to total 1 (asset 5)

## Blueprint structure & factory wiring (audited)
- Single blueprint: `main_bp = Blueprint('main', __name__)` at `app/routes/__init__.py:10` (no `url_prefix`, no blueprint-level `errorhandler` hooks); no other `Blueprint(...)` calls or `register_blueprint` calls exist in `app/`
- Registered only inside `create_app()` (`app/__init__.py:59-60`: `from .routes import main_bp; app.register_blueprint(main_bp)`); factory also calls `register_error_handlers(app)` and `register_cli(app)`
- App package layout: `app/__init__.py` (extensions `db`/`migrate`, `ERROR_HANDLERS`, `register_error_handlers`, `create_app`), `app/config.py`, `app/models.py` (`User`, `SoundAsset`), `app/routes/__init__.py` (all routes), `app/cli.py`
- Routes all on `main_bp`: `/health` (12), `POST /register` (16), `POST /login` (51), `GET /me/echo` (107), `GET /me` (123), `PATCH /me` (132), `GET /admin/ping` (159), `GET /assets` (288), `POST /assets` (317), `GET/PATCH/DELETE /assets/<int:asset_id>` (335/344/366)
- Placement verdict: asset routes are grouped consecutively in the same module; models live only in `app/models.py` (none in route modules); auth/health/admin routes share `main_bp` — acceptable for the current single-API surface; natural future split if the surface grows: `auth_bp` (`/register`, `/login`, `/me*`), `assets_bp` (`/assets*`), `ops_bp` (`/health`, `/admin/ping`)

## Config & secrets
- `app/__init__.py` `create_app(config_name=None)` picks `DevelopmentConfig` / `TestingConfig` / `ProductionConfig` based on `config_name` or `FLASK_ENV` (default `development`), inits `db` + `migrate`, registers `main_bp`, registers app-wide error handlers via `register_error_handlers(app)`, and calls `register_cli(app)`
- `app/config.py` defines `JWT_SECRET_KEY = os.getenv('JWT_SECRET', 'dev-secret-must-change')` and `JWT_ACCESS_TOKEN_LIFETIME_SECONDS = 3600` (1 hour)
- `JWT_SECRET` env var maps to `JWT_SECRET_KEY` in Flask app config
- DB URL envs: `DevelopmentConfig` uses `DATABASE_URL` (fallback `sqlite:///dev.db`), `TestingConfig` uses `TEST_DATABASE_URL` (fallback `sqlite:///:memory:`), `ProductionConfig` uses `DATABASE_URL` (fallback `sqlite:///prod.db`)
- `.env` file (not committed, git-ignored) holds local dev values for `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `DATABASE_URL`, `FLASK_ENV` (values intentionally not recorded here)
- `.env.example` lists `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `DATABASE_URL`, `FLASK_ENV=development` (does not list `TEST_DATABASE_URL`)
- Password hashes stored as Werkzeug scrypt hashes (`scrypt:32768:8:1$...`) in `password_hash` column

## Dev environment
- **DB**: SQLite at `instance/dev.db`
- **Dev URL**: `sqlite:///dev.db`
- **Dev users**: alice (id 1, `password123`, role user), bob (id 2, `securepass123`, role user), carol_renamed (id 3, role user), admin (id 4, `adminpass123`, role admin), ormdemo (id 5, `orodempopass`, role user)
- **Dev demo assets**: ids 1 `Footstep Grass 01` + 2 `Door Creak 01` (both `owner_id=5`, ormdemo, created via flask shell to prove relationships); id 4 `Bob_Asset_One` (`owner_id=2`, bob); id 5 `Alice_Protected_Target` (`owner_id=1`, alice, created as the non-owner test target and left in place); earlier alice test assets 3 and 5 were owner-DELETEd (204) before id 5 was reused
- **Admin creation (local only)**: `app/cli.py` registers `flask --app "app:create_app()" create-admin <username> --password <pw>` (creates or promotes to `role='admin'`); no HTTP "make admin" endpoint exists
- **Flask port**: `5000`
- **Server run**: `python -m flask --app "app:create_app()" run --no-reload --port 5000` (started via `E:\SpookyVault\.venv\Scripts\pythonw.exe`; because of `--no-reload`, restart the process after code edits — kill the flask python/pythonw processes matching `flask` + `5000`, then start again)
- **Python**: 3.14.7; CLI/test commands in this session used `E:\SpookyVault\.venv\Scripts\python.exe` (project also has a `venv\` folder at `E:\SpookyVault\BE106\SoundSnap\venv\`)
- **curl quirk (Windows PowerShell 5.1)**: inline `-d '{"k":"v"}'` loses its quotes; use `-d '{\"k\":\"v\"}'` (space-free values, quotes backslash-escaped) or write JSON to a temp file and use `curl.exe ... -d @payload.json`; values containing spaces require the temp-file form
- **Ad-hoc test scripts**: `test_curl.py`, `test_jwt.py` (untracked) spawn `flask run` on port 5000; `test_app.py`, `test_routes.py` are committed smoke scripts
- **Docker Desktop**: installed and running (Docker 29.10.2); local image `soundsnap:latest` (base `python:3.12-slim`), container runs gunicorn on port 8000 via `--env-file .env`

## Docker (verified 2026-12-24)
- `Dockerfile` (repo root, branch `unit-4-docker`): `FROM python:3.12-slim` → `WORKDIR /app` → `COPY requirements.txt .` → `RUN pip install --no-cache-dir -r requirements.txt` → `COPY app/ ./app/` → `COPY migrations/ ./migrations/` → `ENV PORT=8000` → `EXPOSE 8000` → `CMD gunicorn -w 4 -b 0.0.0.0:${PORT} "app:create_app()"` (shell-form CMD kept so `${PORT}` expands; Docker build emits only the harmless JSONArgsRecommended warning)
- `.dockerignore`: excludes `__pycache__/`, `*.pyc`, `*.pyo`, `*.pyd`, `*$py.class`, `venv/`, `.env`, `.env.*`, `.git/`, `.github/`, `*.log`, `tests/`, `docs/`, `*.md`, `*.db`, `*.sqlite`; does NOT exclude `Dockerfile`/`docker-compose.yml` (comment-only learning line removed)
- `requirements.txt` gained `gunicorn==23.0.0` (was missing even though CMD used gunicorn), then `psycopg2-binary==2.9.10` for Postgres (file is UTF-16 LE, appended UTF-16-safe; pip added transitive `packaging==26.4`)
- `COPY app/ ./app/` (not `COPY app/ .`) because `app/` is a top-level package with `app/__init__.py` defining `create_app()`, so gunicorn's `app:create_app()` resolves `/app/app/__init__.py`
- `docker --version`: 29.10.2 build 57d3ebc; `docker ps` initially empty (Docker Desktop running)
- Build: `docker build -t soundsnap:latest .` succeeded, image `docker.io/library/soundsnap:latest` (base digest `python:3.12-slim@sha256:df5f432e...`)
- Run (detached): `docker run -d --env-file .env -p 8000:8000 --name soundsnap-container soundsnap:latest` → container `91d0d186c716`, Up, `0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp`
- `.env` keys present: `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `DATABASE_URL` (sqlite path, redacted), `FLASK_ENV=development`; no `PORT` (Dockerfile default 8000 used); note `app/config.py` reads `JWT_SECRET` (not `JWT_SECRET_KEY`)
- Health check: `curl.exe -s -i http://localhost:8000/health` → `HTTP/1.1 200 OK`, `Server: gunicorn`, body `{"status": "healthy"}`; gunicorn logs show 23.0.0 listening on `0.0.0.0:8000`, sync worker, 4 workers booted (pids 8–11), no errors
- Caveat: standalone image contains `app/` + `migrations/` + installed deps (no `instance/`), so SQLite DB path in `DATABASE_URL` is created fresh/absent inside the container unless mounted as a volume; health endpoint does not touch the DB
- Lesson/context file `Docker-Project.md` is untracked in repo root

## Docker Compose + Postgres (verified 2026-12-24)
- Design choice: local dev stays on SQLite (`DATABASE_URL=sqlite:///dev.db` in `.env`); Compose overrides `web` `DATABASE_URL` to Postgres via `postgresql+psycopg2://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}` — `app/config.py` already reads `DATABASE_URL`, so no factory/routes changes
- `docker-compose.yml`: services `web` (`build: .`, `image: soundsnap:latest`, `ports: "8000:8000"`, `env_file: .env`, `environment` override for `DATABASE_URL` + `PORT: "8000"`, `depends_on: db: condition: service_healthy`) and `db` (`image: postgres:16`, `POSTGRES_USER/PASSWORD/DB` from Compose interpolation of `.env`, volume `db_data:/var/lib/postgresql/data`, healthcheck `pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB} -p 5432`, interval 5s/timeout 5s/retries 5/start_period 5s); top-level named volume `db_data`
- `.env` / `.env.example` gained `POSTGRES_USER=soundsnap`, `POSTGRES_PASSWORD=<generated locally, not recorded>`, `POSTGRES_DB=soundsnap`; `.env` was converted from UTF-16 LE to UTF-8 (no BOM) because Compose rejected UTF-16; `.env` still git-ignored; `.env.example` values are empty/placeholder and includes `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `DATABASE_URL`, `FLASK_ENV=development`, `POSTGRES_*`
- Driver gotcha: SQLAlchemy 2.1 maps bare `postgresql://` to psycopg 3 (`ModuleNotFoundError: No module named 'psycopg'` in workers); fixed by using `postgresql+psycopg2://` with `psycopg2-binary`
- Verified: `docker compose up -d --build` → `soundsnap-db-1` and `soundsnap-web-1`; `docker compose exec -T web flask --app "app:create_app()" db upgrade` applied `-> 7bc0671f50d8` then `7bc0671f50d8 -> 31fd54927ee3` on `PostgresqlImpl`; `curl.exe -s -i http://localhost:8000/health` → 200 `{"status":"healthy"}`; `depends_on` observed waiting: db Healthy → web Starting
- Volume persistence proof: registered `composecheck` on fresh Postgres volume (id 1), logged in, `POST /assets` created `Compose-Volume-Check-12345` (id 1, owner_id 1, draft/human); `GET /assets` before → total 1; `docker compose down` + `docker compose up -d` (named volume kept) → same JWT `GET /assets` still returns identical asset (total 1); note `docker compose down -v` would wipe it
- README: added "Docker Compose (Postgres)" section (prereqs, `.env` setup, `compose up -d --build`, one-time `db upgrade`, health check, PowerShell curl.exe register→login→POST /assets→GET /assets smoke flow) plus `POSTGRES_*` rows in env var table
- Git hygiene verified: `.env` untracked and ignored (`.gitignore:2:.env`); `.env.example` tracked with placeholders only; no secrets in `git status`
- Pytest status: no pytest suite exists yet (`test_app.py`/`test_routes.py` are plain smoke scripts, untracked `test_curl.py`/`test_jwt.py` are scratch); `pytest` is not installed in `venv`, `E:\SpookyVault\.venv`, or the `web` container (`No module named pytest`), so "run pytest against Compose" is blocked pending a real test suite + dev dependency

## Current git state
- On branch `unit-4-docker`, HEAD `0d5adf8` "Add Docker Compose stack with Postgres and update docs" (10 files: `.dockerignore`, `Dockerfile`, `docker-compose.yml`, `requirements.txt`, `.env.example`, `README.md`, `Project-Summary.md`, `app/__init__.py`, `app/models.py`, `app/routes/__init__.py`); three unit-2 commits exist before it:
  - `b541ed9` Add User and SoundAsset models, role migration, and admin CLI
  - `1633227` Add register, login, JWT guard, profile, and admin routes
  - `8c5aa79` Add README setup docs and project summary notes
- Earlier history: `07c19ab` Initial structure → `5836ee0` README → `d84f2ac` Merge branch → `9bce7d7` Add /health (`main` is at `9bce7d7`; `origin/main` at `07c19ab`; nothing pushed yet)
- Untracked (intentionally left out of commit): `.serena/`, `Docker-Project.md`, `test_curl.py`, `test_jwt.py` (scratch scripts with hardcoded local path/dev passwords); this summary edit after the commit is uncommitted
- Stray `app/routes/_/` duplicate was deleted; raw dev secret values were redacted from this summary before committing
- `.env`, `instance/`, `venv/`, `__pycache__/` are ignored via `.gitignore`

## Lesson evidence slices (2026-12-23, all verified with real curl against the live dev server)
- CRUD happy path (alice): POST 201 → list 200 (total 1) → GET 200 → PATCH 200 (persisted) → DELETE 204 → GET 404
- Non-owner (bob on alice's asset 5): GET/PATCH/DELETE → all 403 `FORBIDDEN` "not the owner of this asset" (authorization, not authentication); no mutation
- Unauthenticated (no `Authorization` header) on all 5 asset routes → all 401 `AUTHENTICATION_ERROR` (authentication, rejected before route logic)
- Nonexistent id (alice, `/assets/99999`): GET/PATCH/DELETE → all 404 `NOT_FOUND` "Asset not found" (resource-existence lookup failure, not authorization)
- Admin `/admin/ping`: anon → 401; alice (role user) → 403 "admin role required"; admin → 200 pong; same JWT after DB role demote → 403, after restore → 200 (DB-backed role check, re-read per request)
- Pagination: multi-page slice with 7 alice assets (`per_page=3` → 3/3/1, page 4 beyond last → empty 200, `per_page=50` → all 7 pages 1, `page=0`/`per_page=51`/`per_page=abc` → 400 `VALIDATION_ERROR`); temp assets cleaned up afterwards
- Git: branch `unit-2-user-model`, HEAD `8c5aa79`; uncommitted `Project-Summary.md`, `app/__init__.py`, `app/models.py`, `app/routes/__init__.py`; untracked `test_curl.py`, `test_jwt.py`; nothing pushed

## Next step
Docker image, Compose + Postgres stack, migrations, health endpoint, volume persistence, README flow, and git hygiene are verified and committed at `0d5adf8` on `unit-4-docker`. Next: add a real pytest suite (health, auth 401/403, asset CRUD/ownership/error/pagination) plus `pytest` dev dependency and run it against the Compose Postgres DB; then commit the updated summary; optionally a status/lock workflow, blueprint split (auth/assets/ops), and SQLite `PRAGMA foreign_keys` on app connections. Compose stack currently running (`soundsnap-web-1`, `soundsnap-db-1` healthy).