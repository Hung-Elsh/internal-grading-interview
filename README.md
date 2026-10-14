# internal-grading-interview

Internal HRM app. Candidates answer interview questions by text or audio. An LLM scorer (Claude) suggests a 1–4 score with reasons, and HR confirms or overrides it before publishing a result.

- `backend/`: FastAPI, PostgreSQL, Redis and an arq worker (Python 3.12, uv)
- `frontend/`: React + Vite + TypeScript. The candidate portal is at `/interview` and the HR pages at `/hr`.

Architecture, data model, endpoints and design choices: **[STRUCTURE.md](STRUCTURE.md)**.

You can run it natively on Windows (below) or with Docker ([Run with Docker](#run-with-docker)).

## Set up (Windows, no Docker)
1. **Install:**
   - Python 3.12 and [uv](https://docs.astral.sh/uv/) (`pip install uv`)
   - Node.js 24+
   - PostgreSQL 16
   - Redis in WSL 2: `wsl --install -d Ubuntu`, then inside Ubuntu run `sudo apt install -y redis-server`
2. **Data pack:** copy the vendor export to `data-mock/business-systems-pack/` (it is gitignored).
3. **Config:** `copy backend\.env.example backend\.env`, then set:
   - `DATABASE_URL` (Postgres password)
   - `TEST_DATABASE_URL`
   - `JWT_SECRET` (32+ characters)
   - `ANTHROPIC_API_KEY`
   - `SCORER_MODEL` (optional; default `claude-opus-5-5`)

   Leave `REDIS_URL` as `redis://localhost:6379/0`.
4. **Backend dependencies.** Pick one option:
   - **uv** (uses the exact versions in `uv.lock`):
     ```
     cd backend
     uv sync
     ```
   - **pip** (the same versions, exported to `requirements*.txt`):
     ```
     cd backend
     py -3.12 -m venv .venv
     .venv\Scripts\activate
     pip install -r requirements.txt -r requirements-dev.txt
     ```
     `requirements.txt` holds the runtime packages and `requirements-dev.txt` adds the test tools (pytest, httpx). With pip, drop the `uv run` prefix from the commands below, e.g. `python -m app.seed`.
5. **Database:**
   ```
   cd backend
   uv run python -m app.scripts.create_databases
   uv run alembic upgrade head
   uv run python -m app.seed
   ```
   The seed is idempotent.
6. **Frontend:** `cd frontend && npm install`

## Run
Use one terminal for each of these:
```
wsl -d Ubuntu --exec sleep infinity                 # keeps Redis running (check: wsl -d Ubuntu -- redis-cli ping)
cd backend  && uv run uvicorn app.main:app --port 8000
cd backend  && uv run arq app.worker.WorkerSettings  # AI scoring worker (optional; paid API calls)
cd frontend && npm run dev                           # http://localhost:5173
```
- **Candidate:** open http://localhost:5173/interview#t=dev-only-token-C9001-do-not-use-in-prod
- **HR:** open http://localhost:5173/hr/login and sign in as `hr.admin@example.com` (or `lan.pham@` / `minh.tran@` / `cto@example.com`) with password `DevOnly-ChangeMe-2026`.
- **API:** Swagger UI at http://localhost:8000/docs; health at `/api/health`.
- **Score seeded answers:** with the worker running, `uv run python -m app.scripts.enqueue_scoring` queues the seeded answers.

## Run with Docker
This needs Docker Desktop (or Docker Engine on EC2) and Node.js 24+ to build the frontend. Python, Postgres and Redis run in containers.
1. Copy the data pack (Set up, step 2).
2. Create `backend/.env` (Set up, step 3). It holds the app's secrets: `JWT_SECRET`, `ANTHROPIC_API_KEY` and `SCORER_MODEL`. Its `DATABASE_URL` and `REDIS_URL` are replaced by the ones in the root `.env`.
3. Copy `.env.example` to `.env` (repo root) and set `POSTGRES_PASSWORD`, using URL-safe characters.
   - `docker-compose.yml` has no built-in values. Every setting comes from this file: Postgres name, user and password, the connection URLs, `APP_PORT`, `PUBLIC_URL`, `ALLOWED_HOSTS` and `COOKIE_SECURE`.
   - A missing value stops `docker compose` with a message naming it.
4. **Build the frontend on your machine.** The image does not build it; it only copies `frontend/build/` into nginx:
   ```
   cd frontend
   npm ci
   npm run build
   ```
   Re-run this after every frontend change, before step 5.
5. Build, start and seed:
   ```
   docker compose up -d --build                         # postgres, redis, migrate, backend, frontend
   docker compose run --rm backend python -m app.seed   # idempotent
   ```
   - The app is at http://localhost:8080.
   - The candidate link is http://localhost:8080/interview#t=dev-only-token-C9001-do-not-use-in-prod.
   - Swagger is at http://localhost:8080/docs.
6. AI scoring worker (optional; paid API calls):
   ```
   docker compose --profile worker up -d
   docker compose exec backend python -m app.scripts.enqueue_scoring
   ```

How it fits together:
- **Backend image:** a builder stage creates `/app/.venv` with `uv sync`, using the lockfile bind-mounted and uv's cache as a BuildKit cache mount. The runtime stage copies only `.venv` and the code: no uv, no cache, no `.env`, and it runs as a non-root user.
  - The dependency layer is rebuilt only when `uv.lock` or `pyproject.toml` change, so a code change rebuilds in seconds.
  - The same image runs `backend`, `worker` and `migrate`, and is built once.
- **Startup order:** `migrate` runs `alembic upgrade head` before `backend` starts.
- **nginx** (the frontend container) serves the host build and proxies `/api` and `/docs` to the backend, so the session cookies stay same-origin.
- **Ports:** only `APP_PORT` is published.
- **Data** lives in the named volumes `pgdata`, `redisdata` and `audio`. These survive `docker compose down`, but `down -v` deletes them.
- **On EC2:** set `PUBLIC_URL` and `ALLOWED_HOSTS` in `.env`, put HTTPS in front, and set `COOKIE_SECURE=true`.

## Test
```
cd backend  && uv run pytest        # unit + flow tests; needs Postgres (TEST_DATABASE_URL) and Redis
cd frontend && npx vitest run       # unit tests
cd frontend && npm run lint && npm run build
```
- The backend tests use their own database, Redis DB 15 and a temporary audio folder, so they never touch dev data.
- The Claude client is faked in tests only.
- The suites cover authorization (a route × identity matrix), SQL injection on every user input, idempotent submission, and the scoring state machine.

## Mock and dev-only
- **Email is mocked.** Nothing is sent: mails are stored in the `mails` table with `is_mock = true` and logged as `MOCK EMAIL (not sent)`.
- **DEV ONLY credentials.** The seeded HR passwords and candidate tokens in `backend/app/seed/data/` are for local use only. C9002's link is expired on purpose.
- **Synthetic data.** Every person in `data-mock/` is made up.
- **No speech-to-text.** Audio answers wait for an HR transcript or a manual score.
