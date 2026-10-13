import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { portalApi, type AnswerInput, type QuestionPage as Page } from '../api/portal'
import { AnswerForm } from '../components/AnswerForm'
import { ErrorNote, Layout } from '../components/Layout'

/** Route entry: a new key per (role, index) remounts the page with fresh state on navigation. */
export function QuestionRoute() {
  const [params] = useSearchParams()
  const roleId = params.get('role') ?? ''
  const index = Number(params.get('index') ?? '1')
  return <QuestionPage key={`${roleId}:${index}`} roleId={roleId} index={index} />
}

function QuestionPage({ roleId, index }: { roleId: string; index: number }) {
  const navigate = useNavigate()
  const [page, setPage] = useState<Page | null>(null)
  const [answered, setAnswered] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const attemptKey = useRef(crypto.randomUUID())

  const load = useCallback(() => portalApi.startRole(roleId) // resumes; never creates a duplicate
    .then(async (session) => ({ answered: session.answered_count, page: await portalApi.question(roleId, index) }))
    .then(({ answered: count, page: loaded }) => { setAnswered(count); setPage(loaded) })
    .catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 401) navigate('/interview')
      else setError(e instanceof Error ? e.message : 'Could not load the question.')
    }), [roleId, index, navigate])

  useEffect(() => { void load() }, [load])

  async function save(input: AnswerInput) {
    if (!page) return
    setSaving(true)
    setError(null)
    try {
      await portalApi.submitAnswer(roleId, page.question.id, input, attemptKey.current)
      attemptKey.current = crypto.randomUUID()
      setNotice('Your answer was received. You can change it until you submit the interview.')
      await load()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save your answer.') // same key on retry
    } finally {
      setSaving(false)
    }
  }

  async function finish() {
    try {
      await portalApi.finish(roleId)
      navigate(`/interview/result?role=${encodeURIComponent(roleId)}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not submit the interview.')
    }
  }

  if (!page) return <Layout title="Question"><ErrorNote message={error} />{!error && <p>Loading…</p>}</Layout>
  const link = (i: number) => `/interview/question?role=${encodeURIComponent(roleId)}&index=${i}`
  const locked = page.session_status === 'submitted'

  return (
    <Layout title={`Question ${page.index} of ${page.total}`}>
      <p className="question">{page.question.text}</p>
      {page.answer && (
        <p className="saved">
          Saved {page.answer.answer_type === 'audio' ? 'audio answer' : 'written answer'} at{' '}
          {new Date(page.answer.submitted_at).toLocaleString()}.
        </p>
      )}
      {notice && <p className="success" role="status">{notice}</p>}
      <ErrorNote message={error} />
      {locked ? (
        <p>This interview has been submitted. <Link to={`/interview/result?role=${encodeURIComponent(roleId)}`}>View result</Link></p>
      ) : (
        <AnswerForm key={page.question.id} initialText={page.answer?.text ?? ''} saving={saving}
          onSubmit={(input) => void save(input)} onChange={() => { attemptKey.current = crypto.randomUUID() }} />
      )}
      <nav className="question-nav">
        <span className="nav-prev">{page.index > 1 && <Link to={link(page.index - 1)}>← Previous</Link>}</span>
        <span className="nav-progress muted">{answered}/{page.total} answered</span>
        <span className="nav-next">
          {page.index < page.total ? <Link to={link(page.index + 1)}>Next →</Link>
            : !locked && <button onClick={() => void finish()} disabled={answered < page.total}>Submit interview</button>}
        </span>
      </nav>
    </Layout>
  )
}
