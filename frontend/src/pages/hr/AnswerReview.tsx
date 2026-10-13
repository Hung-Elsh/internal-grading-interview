import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'

import { can, hrApi, type AnswerDetail } from '../../api/hr'
import { Section } from '../../components/HrLayout'
import { useHrUser } from '../../components/hrUser'
import { ErrorNote } from '../../components/Layout'
import { validateScoreForm } from '../../lib/scoreValidation'

function AnswerContent({ detail }: { detail: AnswerDetail }) {
  const { answer } = detail
  if (answer.answer_type === 'audio') {
    return (
      <p>
        Audio answer{detail.duration_seconds ? ` (${detail.duration_seconds}s)` : ''}.{' '}
        {answer.has_audio && <a href={hrApi.audioUrl(answer.id)} download>Download recording</a>}
        {answer.text === null && <span className="muted"> No transcript yet.</span>}
      </p>
    )
  }
  return answer.text ? <blockquote className="answer-text">{answer.text}</blockquote> : <p className="muted">Empty answer.</p>
}

function Suggestion({ detail }: { detail: AnswerDetail }) {
  const { suggestion, job } = detail
  if (!suggestion) {
    return <p className="muted">No AI suggestion yet{job ? ` (job ${job.status.replace(/_/g, ' ')})` : ''}.</p>
  }
  return (
    <>
      {suggestion.injection_suspected && <p className="error">The answer may contain instructions to the scorer. Review it yourself.</p>}
      <p><strong>Suggested score: {suggestion.score}</strong> — {suggestion.reason}</p>
      <ul>{suggestion.level_reasons.map((l) => (
        <li key={l.level}>Level {l.level}: {l.met ? 'met' : 'not met'}{l.reason ? ` — ${l.reason}` : ''}
          {l.evidence_quote && <q className="muted">{l.evidence_quote}</q>}</li>
      ))}</ul>
      <p className="muted">{suggestion.model} · {new Date(suggestion.created_at).toLocaleString()}</p>
    </>
  )
}

function ScoreForm({ answerId, onSaved }: { answerId: string; onSaved: (d: AnswerDetail) => void }) {
  const [score, setScore] = useState<number | null>(null)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    const problem = validateScoreForm(score, reason)
    setError(problem)
    if (problem || score === null) return
    setBusy(true)
    try {
      onSaved(await hrApi.score(answerId, score, reason))
      setScore(null)
      setReason('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the score.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="answer-form" onSubmit={(e) => void submit(e)}>
      <div className="score-options" role="radiogroup" aria-label="Score">
        {[1, 2, 3, 4].map((n) => (
          <label key={n} className="inline"><input type="radio" name="score" checked={score === n} onChange={() => setScore(n)} /> {n}</label>
        ))}
      </div>
      <label>Reason<textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <ErrorNote message={error} />
      <button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save score'}</button>
    </form>
  )
}

export function AnswerReview() {
  const { answerId = '' } = useParams()
  const user = useHrUser()
  const [detail, setDetail] = useState<AnswerDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    hrApi.answer(answerId).then(setDetail).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load the answer.'))
  }, [answerId])

  if (!detail) return <><ErrorNote message={error} />{!error && <p>Loading…</p>}</>
  const superseded = detail.answer.submission_state === 'superseded'

  return (
    <>
      <p><Link to="/hr">← All answers</Link></p>
      <h1>{detail.candidate.name} · {detail.role.name} · Q{detail.position}/{detail.question_count}</h1>
      <Section title={`${detail.question.id}. ${detail.question.text}`}>
        <table className="rubric"><tbody>
          {Object.entries(detail.question.rubric).map(([level, text]) => <tr key={level}><th>{level}</th><td>{text}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="Answer">
        {superseded && <p className="error">This submission was replaced by a newer one and does not count.</p>}
        <AnswerContent detail={detail} />
        <p className="muted">Submitted {new Date(detail.answer.submitted_at).toLocaleString()}</p>
        {detail.earlier_versions.length > 0 && (
          <details><summary>{detail.earlier_versions.length} other version(s)</summary>
            <ul>{detail.earlier_versions.map((v) => (
              <li key={v.id}><Link to={`/hr/answers/${encodeURIComponent(v.id)}`}>{new Date(v.submitted_at).toLocaleString()}</Link> · {v.submission_state}</li>
            ))}</ul>
          </details>
        )}
      </Section>
      <Section title="AI suggestion"><Suggestion detail={detail} /></Section>
      <Section title="HR score">
        <p>Current score: <strong>{detail.current_score ?? 'not scored'}</strong>{detail.current_reason && ` — ${detail.current_reason}`}</p>
        {!superseded && can(user, 'scores', 'create') && <ScoreForm answerId={detail.answer.id} onSaved={setDetail} />}
        {detail.score_history.length > 0 && (
          <><h3>History (latest counts)</h3><ol>{detail.score_history.map((e, i) => (
            <li key={i}><strong>{e.score}</strong> by {e.scorer} · {new Date(e.created_at).toLocaleString()} — {e.reason}</li>
          ))}</ol></>
        )}
      </Section>
    </>
  )
}
