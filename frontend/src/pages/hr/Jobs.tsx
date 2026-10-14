import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { can, hrApi, JOB_STATUSES, jobStatusLabel as label, type JobEntry } from '../../api/hr'
import { Dropdown } from '../../components/Dropdown'
import { JobBadge } from '../../components/JobBadge'
import { useHrUser } from '../../components/hrUser'
import { ErrorNote } from '../../components/Layout'

/** Every AI scoring job: status, attempts, last error, and Retry for failed ones. */
export function Jobs() {
  const user = useHrUser()
  const [params, setParams] = useSearchParams()
  const [rows, setRows] = useState<JobEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const raw = params.get('status')
  const status = JOB_STATUSES.find((s) => s === raw)
  const allowed = can(user, 'scoring_jobs', 'read')

  useEffect(() => {
    if (!allowed) return
    hrApi.jobs(status).then(setRows).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load scoring jobs.'))
  }, [status, allowed])

  async function retry(job: JobEntry) {
    setBusy(job.id)
    setError(null)
    try {
      await hrApi.retryJob(job.id)
      setRows(await hrApi.jobs(status))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not retry the job.')
    } finally {
      setBusy(null)
    }
  }

  if (!allowed) return <p>You do not have access to scoring jobs.</p>
  return (
    <>
      <h1>AI scoring jobs</h1>
      <div className="toolbar">
        <button type="button" onClick={() => hrApi.jobs(status).then(setRows).catch(() => undefined)}>Refresh</button>
        <Dropdown label={status ? 'Filters (1)' : 'Filters'}>
          <label className="option">Status
            <select value={status ?? ''} onChange={(e) => setParams(e.target.value ? { status: e.target.value } : {})}>
              <option value="">All statuses</option>
              {JOB_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
            </select>
          </label>
        </Dropdown>
      </div>
      <ErrorNote message={error} />
      <table className="data">
        <thead><tr><th>Answer</th><th>Candidate</th><th>Role</th><th>Status</th><th>Attempts</th><th>Last error</th><th>Created</th><th /></tr></thead>
        <tbody>{rows?.map((j) => (
          <tr key={j.id}>
            <td><Link to={`/hr/answers/${encodeURIComponent(j.answer_id)}`}>{j.answer_id}</Link> · {j.question_id}</td>
            <td>{j.candidate_name}</td>
            <td>{j.role ?? '—'}</td>
            <td><JobBadge status={j.status} /></td>
            <td>{j.attempts}</td>
            <td className="muted">{j.last_error ?? ''}</td>
            <td>{new Date(j.created_at).toLocaleString()}</td>
            <td>{j.status === 'failed' && can(user, 'scoring_jobs', 'write') && (
              <button className="small" disabled={busy === j.id} onClick={() => void retry(j)}>
                {busy === j.id ? 'Retrying…' : 'Retry'}</button>)}</td>
          </tr>
        ))}</tbody>
      </table>
      {rows?.length === 0 && <p className="muted">No scoring jobs{status ? ` with status "${label(status)}"` : ''}.</p>}
    </>
  )
}
