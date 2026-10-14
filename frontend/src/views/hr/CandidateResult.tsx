import { useEffect, useState, type FormEvent } from 'react'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'

import { can, hrApi, type Outcome, type ResultSummary } from '../../api/hr'
import { Section } from '../../components/HrLayout'
import { useHrUser } from '../../components/hrUser'
import { ErrorNote } from '../../components/Layout'
import { validateReason } from '../../lib/scoreValidation'

function PublishForm({ summary, onPublished }: { summary: ResultSummary; onPublished: (s: ResultSummary) => void }) {
  const [outcome, setOutcome] = useState<Outcome>(summary.published?.outcome ?? summary.suggested_outcome ?? 'rejected')
  const [reason, setReason] = useState(summary.published?.reason ?? '')
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    const problem = validateReason(reason)
    setError(problem)
    if (problem) return
    try {
      onPublished(await hrApi.publish(summary.candidate.id, summary.role.id, outcome, reason))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not publish the result.')
    }
  }

  return (
    <form className="answer-form" onSubmit={(e) => void submit(e)}>
      <div role="radiogroup" aria-label="Outcome">
        {(['advanced', 'rejected'] as const).map((o) => (
          <label key={o} className="inline"><input type="radio" checked={outcome === o} onChange={() => setOutcome(o)} />
            {o === 'advanced' ? 'Advance to next stage' : 'Do not advance'}{summary.suggested_outcome === o && ' (suggested)'}</label>
        ))}
      </div>
      <label>Reason shown to the candidate<textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <ErrorNote message={error} />
      <button type="submit">{summary.published ? 'Update result' : 'Publish result'}</button>
    </form>
  )
}

export function CandidateResult() {
  const params = useSearchParams()
  const candidateId = params.get('id') ?? ''
  const role = params.get('role') ?? ''
  const user = useHrUser()
  const [summary, setSummary] = useState<ResultSummary | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    hrApi.result(candidateId, role).then(setSummary).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load the result.'))
  }, [candidateId, role])

  if (!summary) return <><ErrorNote message={error} />{!error && <p>Loading…</p>}</>
  return (
    <>
      <p><Link href={`/hr?role=${encodeURIComponent(role)}`}>← Answers for this role</Link></p>
      <h1>{summary.candidate.name} · {summary.role.name}</h1>
      <Section title="Summary">
        <p>Interview: {summary.session_status.replace('_', ' ')} · {summary.answered_count}/{summary.question_count} answered ·{' '}
          {summary.scored_count}/{summary.question_count} scored by HR</p>
        <p>Average HR score: <strong>{summary.average_score ?? '—'}</strong>
          {summary.suggested_outcome && <> · suggested: <strong>{summary.suggested_outcome}</strong> (pass mark 3)</>}</p>
        {summary.published && <p className="success">Published: {summary.published.outcome} — {summary.published.reason}
          <span className="muted"> ({new Date(summary.published.published_at).toLocaleString()})</span></p>}
      </Section>
      {can(user, 'results', 'create') && (
        <Section title={summary.published ? 'Update the published result' : 'Publish the result'}>
          {summary.ready_to_publish ? <PublishForm summary={summary} onPublished={setSummary} />
            : <p className="muted">Available once the interview is submitted and every answer has an HR score.</p>}
        </Section>
      )}
    </>
  )
}
