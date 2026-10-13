# internal-grading-interview

Internal HRM app: candidates answer interview questions (text or audio), an LLM scorer (Claude) suggests a 1–4 score with reasons, and HR confirms or overrides it.

```
backend/    FastAPI + SQLAlchemy (Python 3.12, uv)
frontend/   React + Vite + TypeScript
data-mock/  business-systems-pack (vendor data export, synthetic)
```

> Status: phase A2 (auth). Sections marked *TODO* are filled in by later phases.

## Local setup (Windows, no Docker)

### Prerequisites
- Python 3.12 and [uv](https://docs.astral.sh/uv/) (`pip install uv`)
- Node.js 24+
- PostgreSQL 16 running locally
- Redis inside WSL 2 (Redis has no official native Windows build):
  ```
  wsl --install -d Ubuntu          # admin PowerShell, then reboot
  # inside Ubuntu:
  sudo apt update && sudo apt install -y redis-server
  ```

### Keep Redis running
WSL stops Ubuntu (and Redis with it) when nothing is attached. Keep one terminal open with:
```
wsl -d Ubuntu --exec sleep infinity
```
systemd starts `redis-server` with the distro. Check from Windows: `wsl -d Ubuntu -- redis-cli ping` → `PONG`.

### Backend
```
cd backend
copy .env.example .env      # then set the Postgres password in DATABASE_URL / TEST_DATABASE_URL
uv sync
uv run python -m app.scripts.create_databases
uv run alembic upgrade head
uv run python -m app.seed   # idempotent; safe to re-run
uv run uvicorn app.main:app --reload --port 8000
```

### Seed data
The seed loads `data-mock/business-systems-pack/` (vendor export) first, then `backend/app/seed/data/` (our own mock data, committed with the code):
- `users.json`: HR users and permissions. **DEV ONLY** password for every seeded user: `DevOnly-ChangeMe-2026`.
- `candidates.json`: test candidates with **DEV ONLY** magic-link tokens.
- `questions.json`: role-specific questions added after the shared Q1–Q6.

Rows that fail validation (e.g. a role or HR user that can't be resolved) are skipped and listed in the end-of-seed report. Pack timestamps have no timezone and are stored as UTC. Audio files are copied to `backend/storage/audio/`.
- Health: http://localhost:8000/api/health (`200` when database and Redis are reachable, `503` otherwise)
- Swagger UI: http://localhost:8000/docs
- Tests: `uv run pytest`

### Authentication
- **HR:** `POST /api/auth/login` sets an httpOnly `hr_session` cookie (JWT, `HR_SESSION_TTL_MINUTES`). Seeded dev users: `hr.admin@`, `lan.pham@`, `minh.tran@`, `cto@example.com`, all with the **DEV ONLY** password above. After `LOGIN_MAX_FAILURES` failed logins for an email, it is locked for `LOGIN_LOCKOUT_SECONDS`. Logout revokes the session in Redis.
- **Candidates:** open `http://localhost:5173/interview#t=<token>`. The token sits in the URL fragment, which is never sent to the server; the page posts it to `POST /api/portal/session`, which sets an httpOnly `portal_session` cookie. Dev test link: `#t=dev-only-token-C9001-do-not-use-in-prod` (C9002's link is expired on purpose). A session never outlives its link, and reissuing a link revokes existing sessions.
- Set `COOKIE_SECURE=true` when serving over HTTPS (EC2).

### Frontend
```
cd frontend
npm install
npm run dev                 # http://localhost:5173, proxies /api to :8000
```

### TODO (later phases)
- Auth (A2), portal (A3), HR pages (A4), worker process (A5), mock labels (A6), Docker on EC2 (A7)
