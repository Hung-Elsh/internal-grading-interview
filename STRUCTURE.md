# Architecture

```
frontend/  Next.js (static export) ──/api (JSON, httpOnly cookies)──> backend/ FastAPI ──> PostgreSQL 16
                                                            │  └─ storage/audio (recordings)
                                                            └─ Redis ──> arq worker ──> Claude API
```
Each request goes route → **authorization chain** (Chain of Responsibility: session, then permission) → thin endpoint → **service class** → SQLAlchemy models. Code: `backend/app/{api,services,models,schemas,scorer,seed,core}`, worker in `backend/app/worker.py`, `frontend/src/{app,views,components,api,lib}`. Deployment: `docker-compose.yml`, `backend/Dockerfile` (API, worker and migrations share one image), and `frontend/Dockerfile` (nginx serves the SPA and proxies `/api`). Not in the repo: `.venv/`, `node_modules/`, `frontend/build/`, `backend/storage/`, `.env`.

## Data model
| Area | Tables (key columns) |
|---|---|
| Identity | `users` (argon2 password) · `permissions` · `user_permissions` (read/write/create/delete per permission) · `candidates` (SHA-256 of the magic-link token, expiry) |
| Interview | `position_roles` · `questions` (code, text, `rubric` jsonb with levels 1–4) · `role_questions` (question order per role) · `answer_sessions` (one per candidate + role; `submitted_at`) |
| Answers | `answers`: text or audio (`audio_path`), `transcript` + source (candidate/dataset/hr), `submission_state` (counted/superseded; at most one counted answer per question), `idempotency_key`, `content_hash`, plus the current HR `score`/`reason` |
| Scoring | `scoring_jobs` (status, attempts, last_error; unique per answer + content hash + prompt version) · `llm_scores` (suggested score, per-level reasons with quotes, injection flag, model) · `hr_score_events` (every HR score; the latest wins) · `candidate_results` (published outcome + reason) |
| Imported records | `scoring_sheets`, `hr_reference_scores`, `pipeline_logs`, `mails` (`is_mock` for mails the app "sent") |

Copied fields such as `answers.role` and `pipeline_logs.candidate_name` are refreshed from their foreign key on every write. They are null when the key doesn't resolve.

## API endpoints (`/api`; full schema at `/docs`)
| Group | Who | Endpoints |
|---|---|---|
| Public | anyone | `GET /health` · `POST /auth/login` · `POST /portal/session` (swaps the magic-link token for a cookie) |
| HR session | HR | `GET /auth/me` · `POST /auth/logout` |
| Candidate portal | candidate cookie | `GET /portal/me` · `POST /portal/logout` · `GET /portal/roles` · `POST /portal/sessions` · `GET /portal/questions?role&index` · `POST /portal/answers` (text or audio, `Idempotency-Key`) · `POST /portal/sessions/{role}/submit` · `GET /portal/results?role` |
| HR answers | `answers.read` / `.write` | `GET /hr/roles` · `GET /hr/answers/tree` · `GET /hr/answers/{id}` · `GET /hr/answers/{id}/audio` · `PUT /hr/answers/{id}/transcript` (write) |
| HR scoring | `scores.create`, `scoring_jobs.*` | `POST /hr/answers/{id}/scores` · `GET /hr/jobs?status&page&page_size` (paginated, newest first; returns `{items, total, page, page_size}`) · `POST /hr/jobs/{id}/retry` |
| HR candidates and results | `candidates.*`, `results.*` | `GET /hr/candidates` · `POST /hr/candidates/{id}/link` · `GET`/`POST /hr/candidates/{id}/result` |

## From submission to score
1. **Submit:** `POST /portal/answers` checks the session, size and type, and the audio file signature.
   - A repeated `Idempotency-Key`, or the same content again, returns the existing answer.
   - Otherwise the previous answer becomes `superseded` and the new one is `counted`.
   - A mock "answer received" mail is recorded.
2. **Queue:** in the same transaction a `scoring_jobs` row is created.
   - With text, it is `queued` and its id is sent to Redis after the commit.
   - With no text (audio not yet transcribed, or an empty answer), it is `needs_a_person` and the model is never called.
   - An HR transcript creates a new queued job for that text.
   - Answers imported by the seed are never sent to the AI. Each gets a `needs_a_person` job ("imported") and HR scores it by hand.
3. **Score:** the worker claims the job atomically and calls Claude.
   - The guide goes in the system prompt and the answer inside `<candidate_answer>` tags, as data.
   - The reply must follow a strict JSON schema.
4. **Check:** every evidence quote must appear in the answer, and the score must equal the highest level met, with all lower levels met. A bad reply gets one re-ask.
5. **Outcome:**
   - `scored`: suggestion stored.
   - `needs_a_person`: possible injection; the suggestion is kept and flagged.
   - `queued` again: rate limit, 5xx or network error, retried with backoff, 3 attempts in total.
   - `failed`: anything else, with no score and never a default. HR can **Retry**.
   - **Retry** is also offered on a `needs_a_person` job the AI never saw (an imported typed answer). It's refused when there's no text, or when the AI already flagged the answer. The server decides and sends `can_retry`.

   A sweep every minute re-sends queued jobs that nobody holds.
6. **Decide:** HR sees the suggestion and its reasons and saves a 1–4 score with a reason. The latest score wins and history is kept. Once every answer has an HR score, HR publishes the result, which the candidate sees on the result page.

## Frontend refactor: Vite → Next.js
The first version used React + Vite + react-router. The brief asks for Next.js, so the frontend was moved to **Next.js 16 (App Router)** with no change to the backend:
- **History kept.** `src/pages/` was renamed (`git mv`) to `src/views/`, since Next reserves `pages/` for its older router. The views keep their history, and `src/app/` holds thin route files that render them. Components, the API client and the validation helpers didn't move.
- **Static export** (`output: 'export'` into `build/`). Every page is a client component that calls the FastAPI JSON API, which owns data, rules and permissions; Next adds no server code. nginx still serves the files and proxies `/api`, so cookies stay same-origin. The Docker rule (build on the host, copy the output) is unchanged.
- **URLs carry ids in the query string** (`/hr/answers?id=…`, `/hr/candidates/result?id=…&role=…`). A static export can't resolve dynamic paths at request time.
- **Dev:** `next dev` on :5173 rewrites `/api/*` to :8000, as the Vite proxy did.
- **nginx maps navigation payloads.** On link clicks the client router fetches a flat `…/__next.a.b.__PAGE__.txt`, while the export stores it nested (`…/__next.a/b/__PAGE__.txt`). `frontend/nginx.conf` rewrites one into the other; without it, client-side navigation returns 404.

## What we chose not to build
- **Speech-to-text.** Audio waits for a person, or for a transcript typed by HR; the AI never scores text that doesn't exist.
- **Real email.** Mails are stored in `mails` (`is_mock = true`) and logged; the portal confirms on screen instead.
- **AI scores counting on their own.** The suggestion is advice; only HR scores reach the result.
- **Two-scorer workflow.** One HR score per answer (latest wins) replaces the old double scoring.
- **Admin screens** for users, permissions, roles and questions: these are seeded from JSON. There are also no candidate passwords; magic links only.
- **`hr_time_log.csv`** analytics and **video** answers. Text and audio only.
- **Live updates.** No websockets; HR refreshes the Jobs page.
- **Orchestration beyond Compose.** One `docker-compose.yml` (nginx + API + worker + Postgres + Redis) covers local use and a single EC2 host. There's no Kubernetes, no autoscaling, and no managed DB or queue.
