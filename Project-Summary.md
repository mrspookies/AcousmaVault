# Project SoundSnap — BE106 Backend

## Core resources & models
- **users** table: `id` (PK), `username` (UNIQUE), `password_hash`, `role` (default `'user'`), `created_at`
- **sound_assets** table: `id` (PK), `owner_id` (FK → user.id), `title`, `file_format`, `tags`, `status`, `locked_by`, `created_at`, `updated_at`
- `User` model: `id`(PK), `username`(UNIQUE), `password_hash`, `role`(String(32), default `'user'`, server_default `'user'`), `created_at`
- `SoundAsset` model: `id`(PK), `owner_id`(FK→user.id), `title`, `format`, `tags`, `status`, `locked_by`, `created_at`, `updated_at`
- Migrations: `7bc0671f50d8` (initial User + SoundAsset) → `31fd54927ee3` (Add role column to user; batch_alter_table add `role` NOT NULL server_default `'user'`)

## Auth & routes
- **Login route**: `POST /login` in `app/routes/__init__.py` — verifies username/password via `check_password_hash()`, issues a JWT (PyJWT HS256) on success, returns `401 Invalid credentials` on failure
- **Register route**: `POST /register` in same file — validates username (3–32 chars) and password (8–64 chars), hashes with `generate_password_hash()`, returns 201 on success, 400/409 on error
- **Protected routes**: `GET /me/echo` (returns `g.user_id`) and `GET /me` (returns `id`, `username`, `created_at` for `g.user_id`; 404 if user missing), both guarded by `@jwt_required` decorator that reads `Authorization: Bearer …`, decodes with `JWT_SECRET_KEY` + `HS256`, sets `flask.g.user_id`
- **Profile update**: `PATCH /me` (same file, `@jwt_required`) loads user by `g.user_id`, applies only `PROFILE_UPDATABLE_FIELDS = ('username',)` (extra body keys silently ignored), validates username 3–32 chars + uniqueness (400/409), commits, returns same `serialize_profile()` shape as `GET /me`
- `serialize_profile(user)` helper returns `{id, username, created_at}`; `/me` never returns `password_hash`; no token → 401 `AUTHENTICATION_ERROR` "Missing or invalid Authorization header"
- **Verified cross-account isolation (curl)**: token_A (`sub:"1"`, alice) GET/PATCH `/me` only affects id 1; token_B (`sub:"2"`, bob) PATCH with `{"id":1,"username":"alice_hacked"}` ignores `id` and renames only id 2; alice stayed `alice_x`; usernames restored to `alice`/`bob` after test
- Note: `User.query.get()` is legacy in SQLAlchemy 2.x (emits `LegacyAPIWarning`); prefer `db.session.get(User, g.user_id)` on next touch
- **Admin route**: `GET /admin/ping` (same file) — `@jwt_required` token check (401) then DB role check `user.role == 'admin'` loaded via `db.session.get(User, g.user_id)` (403 `FORBIDDEN` "admin role required"); admin gets 200 `{"code":"OK","message":"pong","admin":"<username>"}`; role never read from body/query/headers (verified: admin 200, alice/bob 403, no/tampered token 401, alice + `?role=admin` + `{"role":"admin"}` body still 403)
- No other auth routes (login, register) are currently guarded; full auth guard is future work

## 401 vs 403 status semantics (verified curl matrix)
- 401 `AUTHENTICATION_ERROR` = token/identity failure, raised by `@jwt_required` (missing header → "Missing or invalid Authorization header"; malformed/bad token `Bearer abc.def.ghi` → "Invalid token"; expired → "Token expired")
- 403 `FORBIDDEN` = identity valid but role insufficient, raised by route role check ("admin role required")
- Matrix (real curl calls; bad token = `Bearer abc.def.ghi`; valid token = alice `role='user'`):
  - `GET /me/echo`: no token → 401 `AUTHENTICATION_ERROR`; bad token → 401 `AUTHENTICATION_ERROR`; valid non-admin → 200 `{"code":"OK","user_id":1}`
  - `GET /me`: no token → 401; bad token → 401; valid non-admin → 200 profile (`id`, `username`, `created_at`)
  - `PATCH /me` (body `{}`): no token → 401; bad token → 401; valid non-admin → 200 profile (no change)
  - `GET /admin/ping`: no token → 401; bad token → 401; valid non-admin → 403 `FORBIDDEN` "admin role required"
- All routes matched the intended contract; no 401/403 mismatches found

## Config & secrets
- `app/__init__.py` `create_app(config_name=None)` picks `DevelopmentConfig` / `TestingConfig` / `ProductionConfig` based on `config_name` or `FLASK_ENV` (default `development`), inits `db` + `migrate`, registers `main_bp`, and calls `register_cli(app)`
- `app/config.py` defines `JWT_SECRET_KEY = os.getenv('JWT_SECRET', 'dev-secret-must-change')` and `JWT_ACCESS_TOKEN_LIFETIME_SECONDS = 3600` (1 hour)
- `JWT_SECRET` env var maps to `JWT_SECRET_KEY` in Flask app config
- DB URL envs: `DevelopmentConfig` uses `DATABASE_URL` (fallback `sqlite:///dev.db`), `TestingConfig` uses `TEST_DATABASE_URL` (fallback `sqlite:///:memory:`), `ProductionConfig` uses `DATABASE_URL` (fallback `sqlite:///prod.db`)
- `.env` file (not committed, git-ignored) holds local dev values for `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `DATABASE_URL`, `FLASK_ENV` (values intentionally not recorded here)
- `.env.example` lists `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `DATABASE_URL`, `FLASK_ENV=development` (does not list `TEST_DATABASE_URL`)
- Password hashes stored as Werkzeug scrypt hashes (`scrypt:32768:8:1$...`) in `password_hash` column

## Dev environment
- **DB**: SQLite at `instance/dev.db`
- **Dev URL**: `sqlite:///dev.db`
- **Dev users**: alice (id 1, `password123`, role user), bob (id 2, `securepass123`, role user), carol_renamed (id 3, role user), admin (id 4, `adminpass123`, role admin)
- **Admin creation (local only)**: `app/cli.py` registers `flask --app "app:create_app()" create-admin <username> --password <pw>` (creates or promotes to `role='admin'`); no HTTP "make admin" endpoint exists
- **Flask port**: `5000`
- **Server run**: `python -m flask --app "app:create_app()" run --no-reload --port 5000` (started via `E:\SpookyVault\.venv\Scripts\pythonw.exe`; because of `--no-reload`, restart the process after code edits — kill the flask python/pythonw processes matching `flask` + `5000`, then start again)
- **Python**: 3.14.7; CLI/test commands in this session used `E:\SpookyVault\.venv\Scripts\python.exe` (project also has a `venv\` folder at `E:\SpookyVault\BE106\SoundSnap\venv\`)
- **curl quirk (Windows PowerShell 5.1)**: inline `-d '{"k":"v"}'` has its quotes stripped by PowerShell; write the JSON to a temp file and use `curl.exe ... -d @payload.json`
- **Ad-hoc test scripts**: `test_curl.py`, `test_jwt.py` (untracked) spawn `flask run` on port 5000; `test_app.py`, `test_routes.py` are committed smoke scripts

## Current git state
- On branch `unit-2-user-model`, HEAD `9bce7d7`; all unit-2 work is uncommitted
- Commits so far: `07c19ab` Initial structure → `5836ee0` README → `d84f2ac` Merge branch → `9bce7d7` Add /health endpoint
- Modified: `README.md`, `app/__init__.py`, `app/config.py`, `app/routes/__init__.py`
- Untracked: `Project-Summary.md`, `app/cli.py`, `app/models.py`, `migrations/` (includes `31fd54927ee3_add_role_column_to_user.py`), `test_curl.py`, `test_jwt.py`, and stray `app/routes/_/__init__.py` (duplicate from an earlier escaped-path write — delete before committing)
- `.env`, `instance/`, `venv/`, `__pycache__/` are ignored via `.gitignore`
- Remote `main` may be behind local `main` (earlier `git push origin main` timeouts)

## Next step
Clean up (delete stray `app/routes/_/`, decide fate of `test_curl.py`/`test_jwt.py`), update README run instructions (`flask --app "app:create_app()" run`) and document `create-admin` + `/admin/ping`, then commit the `unit-2-user-model` work (User/SoundAsset models, role migration `31fd54927ee3`, config, login/JWT, `/me` GET+PATCH, `create-admin` CLI, `/admin/ping` guard, docs) and push.