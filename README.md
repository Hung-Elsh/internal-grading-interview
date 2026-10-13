# internal-grading-interview

Internal HRM app: candidates answer interview questions (text or audio), an LLM scorer (Claude) suggests a 1–4 score with reasons, and HR confirms or overrides it.

```
backend/    FastAPI + SQLAlchemy (Python 3.12, uv)
frontend/   React + Vite + TypeScript
data-mock/  business-systems-pack (vendor data export, synthetic)
```

> Status: phase A3 (candidate portal). Sections marked *TODO* are filled in by later phases.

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

### Candidate portal
1. Open the magic link, e.g. http://localhost:5173/interview#t=dev-only-token-C9001-do-not-use-in-prod
2. Choose a role. Questions are shown one at a time at `/interview/question?role=<role>&index=<n>`; reloading shows the same question and the saved answer.
3. Answer in writing (max `MAX_TEXT_ANSWER_CHARS`) or upload audio (`.m4a`, `.mp3`, `.wav`, `.webm`, max `MAX_AUDIO_BYTES`; the file signature is checked). Recordings are stored in `backend/storage/audio/` as `<candidate-name>-<YYYYMMDDHHMMSS>.<ext>` (UTC); a same-second upload gets a `-2`, `-3`, ... suffix and never overwrites an existing file. Saving again replaces the answer; only the latest counts. Retried submits (same `Idempotency-Key`) or identical content never create a second answer.
4. Submit the interview once every question is answered. The result page shows "pending" until HR publishes a result.

**MOCK email:** "answer received" and "interview submitted" notifications are not sent. They are stored in the `mails` table with `is_mock = true` and logged as `MOCK EMAIL (not sent)`.

### Frontend
```
cd frontend
npm install
npm run dev                 # http://localhost:5173, proxies /api to :8000
npx vitest run              # frontend unit tests
```

### TODO (later phases)
- Auth (A2), portal (A3), HR pages (A4), worker process (A5), mock labels (A6), Docker on EC2 (A7)
