# internal-grading-interview

Internal HRM app. Candidates answer interview questions by text or audio. An LLM scorer (Claude) suggests a 1–4 score with reasons, and HR confirms or overrides it before publishing a result.

## Tech stack
| Part | Technology |
|---|---|
| Frontend (`frontend/`) | **Next.js 16** (App Router, static export), React 19, TypeScript. Tests with Vitest, lint with oxlint. The candidate area is at `/interview` and the HR area at `/hr`. |
| Backend (`backend/`) | **Python 3.12**, FastAPI, SQLAlchemy 2 (async, asyncpg) and Alembic, Pydantic settings, argon2 passwords plus a JWT in an httpOnly cookie. Dependencies managed with uv. Tests with pytest. |
| AI scoring | Background **arq** worker on Redis. Claude through the official Anthropic SDK (`SCORER_MODEL`) with structured JSON output. |
| Data | **PostgreSQL 16**. **Redis** (job queue, session revocation, login throttle). Audio files on disk or in a Docker volume. |
| Deployment | Docker Compose: nginx serves the frontend and proxies `/api`, plus the API, worker, Postgres and Redis. |

Architecture, data model, endpoints and design choices: **[STRUCTURE.md](STRUCTURE.md)**.

You can run it natively on Windows (below) or with Docker ([Run with Docker](#run-with-docker)).

## Branches
1. main: final source code
2. phase/1.0: init and basic HRM app
3. phase/2.0: integate with LLM model to giving score suggestion
4. phase/3.0: refactor with next.js and improve with brief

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
cd frontend && npm run dev                           # Next.js dev server: http://localhost:5173 (proxies /api to :8000)
```
- **Candidate:** open http://localhost:5173/interview#t=dev-only-token-C9001-do-not-use-in-prod
- **HR:** open http://localhost:5173/hr/login and sign in as `hr.admin@example.com` (or `lan.pham@` / `minh.tran@` / `cto@example.com`) with password `DevOnly-ChangeMe-2026`.
- **API:** Swagger UI at http://localhost:8000/docs; health at `/api/health`.
- **AI scoring applies to new answers only.** Answers imported by the seed get a `needs_a_person` job, so HR scores them by hand. An HR transcript on an imported audio answer counts as new content and is queued for the AI.
- **Manual Retry.** On an imported typed answer, or a failed job, HR can press **Retry** (answer page or AI jobs page) to queue it for the AI. The server decides when Retry is allowed. It is refused for audio with no transcript, empty answers, and answers the AI already flagged.

## Run with Docker
This needs Docker Desktop (or Docker Engine on EC2) and Node.js 24+ to build the frontend. Python, Postgres and Redis run in containers.
1. Copy the data pack (Set up, step 2).
2. Create `backend/.env` (Set up, step 3). It holds the app's secrets: `JWT_SECRET`, `ANTHROPIC_API_KEY` and `SCORER_MODEL`. Its `DATABASE_URL` and `REDIS_URL` are replaced by the ones in the root `.env`.
3. Copy `.env.example` to `.env` (repo root) and set `POSTGRES_PASSWORD`, using URL-safe characters.
   - `docker-compose.yml` has no built-in values. Every setting comes from this file: Postgres name, user and password, the connection URLs, `APP_PORT`, `PUBLIC_URL`, `ALLOWED_HOSTS` and `COOKIE_SECURE`.
   - A missing value stops `docker compose` with a message naming it.
4. **Build the frontend on your machine.** `next build` writes a static export to `frontend/build/`, and the image only copies that folder into nginx:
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
cd frontend && npm test            # unit tests (Vitest)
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

## TODO:

- Improve UX, enhance the HR user experience in grading pages
