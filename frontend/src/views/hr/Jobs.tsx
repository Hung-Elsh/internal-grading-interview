import { useEffect, useState } from 'react'
import Link from 'next/link'
import { usePathname, useRouter, useSearchParams } from 'next/navigation'

import { can, hrApi, JOB_STATUSES, jobStatusLabel as label, type JobEntry, type JobPage } from '../../api/hr'
import { Dropdown } from '../../components/Dropdown'
import { JobBadge } from '../../components/JobBadge'
import { useHrUser } from '../../components/hrUser'
import { ErrorNote } from '../../components/Layout'
import { pageInfo, parsePage } from '../../lib/pagination'
import { routes } from '../../lib/routes'

function Pager({ data, onPage }: { data: JobPage; onPage: (page: number) => void }) {
  const info = pageInfo(data.total, data.page, data.page_size)
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" disabled={!info.hasPrev} onClick={() => onPage(data.page - 1)}>← Previous</button>
      <span className="muted">
        {info.from}–{info.to} of {data.total} · page {Math.min(data.page, info.pages)} of {info.pages}
      </span>
      <button type="button" disabled={!info.hasNext} onClick={() => onPage(data.page + 1)}>Next →</button>
    </nav>
  )
}

/** Every AI scoring job, newest first, one server page at a time: status, attempts, last error, Retry. */
export function Jobs() {
  const user = useHrUser()
  const params = useSearchParams()
  const router = useRouter()
  const pathname = usePathname()
  const [data, setData] = useState<JobPage | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const raw = params.get('status')
  const status = JOB_STATUSES.find((s) => s === raw)
  const page = parsePage(params.get('page'))
  const allowed = can(user, 'scoring_jobs', 'read')

  useEffect(() => {
    if (!allowed) return
    hrApi.jobs(status, page).then(setData).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load scoring jobs.'))
  }, [status, page, allowed])

  /** Filter and page live in the URL; a new filter starts again at page 1. */
  function go(next: { status?: string; page?: number }) {
    const query = new URLSearchParams()
    const nextStatus = next.status ?? status ?? ''
    if (nextStatus) query.set('status', nextStatus)
    if ((next.page ?? 1) > 1) query.set('page', String(next.page))
    router.replace(query.size ? `${pathname}?${query}` : pathname)
  }

  async function retry(job: JobEntry) {
    setBusy(job.id)
    setError(null)
    try {
      await hrApi.retryJob(job.id)
      setData(await hrApi.jobs(status, page))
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
        <button type="button" onClick={() => hrApi.jobs(status, page).then(setData).catch(() => undefined)}>Refresh</button>
        <Dropdown label={status ? 'Filters (1)' : 'Filters'}>
          <label className="option">Status
            <select value={status ?? ''} onChange={(e) => go({ status: e.target.value, page: 1 })}>
              <option value="">All statuses</option>
              {JOB_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
            </select>
          </label>
        </Dropdown>
      </div>
      <ErrorNote message={error} />
      <table className="data">
        <thead><tr><th>Answer</th><th>Candidate</th><th>Role</th><th>Status</th><th>Attempts</th><th>Last error</th><th>Created</th><th /></tr></thead>
        <tbody>{data?.items.map((j) => (
          <tr key={j.id}>
            <td><Link href={routes.answer(j.answer_id)}>{j.answer_id}</Link> · {j.question_id}</td>
            <td>{j.candidate_name}</td>
            <td>{j.role ?? '—'}</td>
            <td><JobBadge status={j.status} /></td>
            <td>{j.attempts}</td>
            <td className="muted">{j.last_error ?? ''}</td>
            <td>{new Date(j.created_at).toLocaleString()}</td>
            <td>{j.can_retry && can(user, 'scoring_jobs', 'write') && (
              <button className="small" disabled={busy === j.id} onClick={() => void retry(j)}>
                {busy === j.id ? 'Retrying…' : 'Retry'}</button>)}</td>
          </tr>
        ))}</tbody>
      </table>
      {data?.total === 0 && <p className="muted">No scoring jobs{status ? ` with status "${label(status)}"` : ''}.</p>}
      {data && data.total > 0 && <Pager data={data} onPage={(p) => go({ page: p })} />}
    </>
  )
}
