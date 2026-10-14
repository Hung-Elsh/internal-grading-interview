import { postJson, request } from './client'

export type Flags = { read: boolean; write: boolean; create: boolean; delete: boolean }
export type HrUser = { id: string; user_name: string; email: string; permissions: Record<string, Flags> }
export type SessionStatus = 'not_started' | 'in_progress' | 'submitted'
export type Outcome = 'advanced' | 'rejected'
export type JobStatus = 'queued' | 'scored' | 'failed' | 'needs_a_person'
export const JOB_STATUSES: JobStatus[] = ['queued', 'scored', 'needs_a_person', 'failed']
export const JOBS_PAGE_SIZE = 10
export const jobStatusLabel = (status: JobStatus) => status.replace(/_/g, ' ')

export type TreeRole = {
  role_id: string
  role_name: string
  candidates: {
    candidate_id: string
    candidate_name: string
    session_status: SessionStatus
    question_count: number
    scored_count: number
    answers: {
      answer_id: string
      question_id: string
      position: number
      answer_type: 'text' | 'audio'
      score: number | null // HR score: the one that counts
      suggested_score: number | null // latest AI suggestion
      job_status: JobStatus | null
    }[]
  }[]
}

export type AnswerVersion = {
  id: string
  answer_type: 'text' | 'audio'
  text: string | null
  has_audio: boolean
  submitted_at: string
  submission_state: 'counted' | 'superseded'
}

export type AnswerDetail = {
  answer: AnswerVersion
  duration_seconds: number | null
  question: { id: string; text: string; rubric: Record<string, string> }
  position: number
  question_count: number
  role: { id: string; name: string }
  candidate: { id: string; name: string; email: string }
  session_status: SessionStatus
  earlier_versions: AnswerVersion[]
  suggestion: {
    score: number
    reason: string
    level_reasons: { level: number; met: boolean; evidence_quote?: string; reason?: string }[]
    injection_suspected: boolean
    model: string
    created_at: string
  } | null
  job: { id: string; status: JobStatus; attempts: number; last_error: string | null; can_retry: boolean } | null
  current_score: number | null
  current_reason: string | null
  score_history: { score: number; reason: string; scorer: string; created_at: string }[]
}

export type CandidateEntry = {
  id: string
  candidate_name: string
  email: string
  link_status: 'active' | 'expired' | 'none'
  link_expires_at: string | null
}

export type JobEntry = {
  id: string
  answer_id: string
  candidate_name: string
  role: string | null
  question_id: string
  status: JobStatus
  attempts: number
  last_error: string | null
  prompt_version: string
  created_at: string
  started_at: string | null
  finished_at: string | null
  can_retry: boolean // server rule: failed, or waiting for a person and never seen by the AI
}

export type JobPage = { items: JobEntry[]; total: number; page: number; page_size: number }

export type IssuedLink = { candidate_id: string; url: string; expires_at: string }

export type ResultSummary = {
  candidate: { id: string; name: string }
  role: { id: string; name: string }
  session_status: SessionStatus
  question_count: number
  answered_count: number
  scored_count: number
  average_score: string | null
  suggested_outcome: Outcome | null
  ready_to_publish: boolean
  published: { outcome: Outcome; reason: string; published_at: string } | null
}

const qs = (params: Record<string, string | undefined>) =>
  new URLSearchParams(Object.entries(params).filter((e): e is [string, string] => !!e[1])).toString()

export const hrApi = {
  login: (email: string, password: string) => postJson<HrUser>('/auth/login', { email, password }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  me: () => request<HrUser>('/auth/me'),
  roles: () => request<{ role_id: string; role_name: string }[]>('/hr/roles'),
  tree: (f: { role?: string; q?: string; unscored?: boolean }) =>
    request<TreeRole[]>(`/hr/answers/tree?${qs({ role: f.role, q: f.q, unscored: f.unscored ? 'true' : undefined })}`),
  answer: (id: string) => request<AnswerDetail>(`/hr/answers/${encodeURIComponent(id)}`),
  audioUrl: (id: string) => `/api/hr/answers/${encodeURIComponent(id)}/audio`,
  score: (id: string, score: number, reason: string) =>
    postJson<AnswerDetail>(`/hr/answers/${encodeURIComponent(id)}/scores`, { score, reason }),
  saveTranscript: (id: string, transcript: string) =>
    request<AnswerDetail>(`/hr/answers/${encodeURIComponent(id)}/transcript`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ transcript }),
    }),
  jobs: (status: JobStatus | undefined, page: number, pageSize = JOBS_PAGE_SIZE) =>
    request<JobPage>(`/hr/jobs?${qs({ status, page: String(page), page_size: String(pageSize) })}`),
  retryJob: (id: string) => request<JobEntry>(`/hr/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
  candidates: (q: string) => request<CandidateEntry[]>(`/hr/candidates?${qs({ q })}`),
  issueLink: (id: string) => request<IssuedLink>(`/hr/candidates/${encodeURIComponent(id)}/link`, { method: 'POST' }),
  result: (id: string, role: string) =>
    request<ResultSummary>(`/hr/candidates/${encodeURIComponent(id)}/result?${qs({ role })}`),
  publish: (id: string, role: string, outcome: Outcome, reason: string) =>
    postJson<ResultSummary>(`/hr/candidates/${encodeURIComponent(id)}/result`, { role_id: role, outcome, reason }),
}

export function can(user: HrUser | null, permission: string, action: keyof Flags): boolean {
  return !!user?.permissions[permission]?.[action]
}
