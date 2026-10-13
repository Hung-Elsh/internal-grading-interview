import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { portalApi, type Candidate, type RoleSession } from '../api/portal'
import { ErrorNote, Layout } from '../components/Layout'
import { takeTokenFromHash } from '../lib/magicLink'

type State = { kind: 'loading' } | { kind: 'invalid' } | { kind: 'ready'; candidate: Candidate; roles: RoleSession[] }

async function signIn(): Promise<Candidate> {
  const token = takeTokenFromHash()
  return token ? portalApi.startPortalSession(token) : portalApi.me()
}

export function InterviewEntry() {
  const [state, setState] = useState<State>({ kind: 'loading' })
  const [error, setError] = useState<string | null>(null)
  const started = useRef(false) // StrictMode runs effects twice; the token may be used only once
  const navigate = useNavigate()

  useEffect(() => {
    if (started.current) return
    started.current = true
    signIn()
      .then(async (candidate) => setState({ kind: 'ready', candidate, roles: await portalApi.roles() }))
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 401) setState({ kind: 'invalid' })
        else setError(e instanceof Error ? e.message : 'Something went wrong.')
      })
  }, [])

  async function open(role: RoleSession) {
    if (role.status === 'submitted') return navigate(`/interview/result?role=${encodeURIComponent(role.role_id)}`)
    try {
      const session = await portalApi.startRole(role.role_id)
      navigate(`/interview/question?role=${encodeURIComponent(role.role_id)}&index=${session.next_index}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not start the interview.')
    }
  }

  if (state.kind === 'invalid') {
    return (
      <Layout title="Link not valid">
        <p>This interview link is invalid or has expired. Please contact HR for a new link.</p>
      </Layout>
    )
  }
  if (state.kind === 'loading') {
    return <Layout title="Welcome"><ErrorNote message={error} />{!error && <p>Loading…</p>}</Layout>
  }
  return (
    <Layout title={`Welcome, ${state.candidate.candidate_name}`}>
      <p>Choose the role you are interviewing for. You will answer one question at a time, in writing or with an audio recording. You can leave and come back with the same link.</p>
      <ErrorNote message={error} />
      <ul className="role-list">
        {state.roles.map((role) => (
          <li key={role.role_id} className="card">
            <div>
              <strong>{role.role_name}</strong>
              <div className="muted">
                {role.question_count} questions
                {role.status !== 'not_started' && ` · ${role.answered_count}/${role.question_count} answered`}
                {role.status === 'submitted' && ' · submitted'}
              </div>
            </div>
            <button onClick={() => void open(role)}>
              {role.status === 'not_started' ? 'Start' : role.status === 'in_progress' ? 'Continue' : 'View result'}
            </button>
          </li>
        ))}
      </ul>
    </Layout>
  )
}
