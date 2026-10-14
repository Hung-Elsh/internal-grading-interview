# internal-grading-interview

Internal HRM app. Candidates answer interview questions by text or audio. An LLM scorer (Claude) suggests a 1–4 score with reasons, and HR confirms or overrides it before publishing a result.

- `backend/`: FastAPI, PostgreSQL, Redis and an arq worker (Python 3.12, uv)
- `frontend/`: React + Vite + TypeScript. The candidate portal is at `/interview` and the HR pages at `/hr`.

Architecture, data model, endpoints and design choices: **[STRUCTURE.md](STRUCTURE.md)**.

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
