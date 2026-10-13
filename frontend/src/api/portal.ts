import { postJson, request } from './client'

export type SessionStatus = 'not_started' | 'in_progress' | 'submitted'

export type Candidate = { id: string; candidate_name: string }

export type RoleSession = {
  role_id: string
  role_name: string
  status: SessionStatus
  question_count: number
  answered_count: number
  next_index: number
}

export type Answer = {
  id: string
  question_id: string
  answer_type: 'text' | 'audio'
  text: string | null
  has_audio: boolean
  submitted_at: string
  submission_state: 'counted' | 'superseded'
}

export type QuestionPage = {
  role_id: string
  index: number
  total: number
  question: { id: string; text: string }
  answer: Answer | null
  session_status: SessionStatus
}

export type Result = {
  role_id: string
  role_name: string
  session_status: SessionStatus
  status: 'pending' | 'published'
  outcome: 'advanced' | 'rejected' | null
  reason: string | null
  published_at: string | null
}

export type AnswerInput =
  | { kind: 'text'; text: string }
  | { kind: 'audio'; file: File }

export const portalApi = {
  startPortalSession: (token: string) => postJson<Candidate>('/portal/session', { token }),
  me: () => request<Candidate>('/portal/me'),
  roles: () => request<RoleSession[]>('/portal/roles'),
  startRole: (roleId: string) => postJson<RoleSession>('/portal/sessions', { role_id: roleId }),
  question: (roleId: string, index: number) =>
    request<QuestionPage>(`/portal/questions?${new URLSearchParams({ role: roleId, index: String(index) })}`),
  finish: (roleId: string) =>
    request<RoleSession>(`/portal/sessions/${encodeURIComponent(roleId)}/submit`, { method: 'POST' }),
  result: (roleId: string) => request<Result>(`/portal/results?${new URLSearchParams({ role: roleId })}`),

  submitAnswer(roleId: string, questionId: string, input: AnswerInput, idempotencyKey: string) {
    const form = new FormData()
    form.set('role_id', roleId)
    form.set('question_id', questionId)
    form.set('answer_type', input.kind)
    if (input.kind === 'text') form.set('text', input.text)
    else form.set('audio', input.file, input.file.name)
    return request<Answer>('/portal/answers', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: form,
    })
  },
}
