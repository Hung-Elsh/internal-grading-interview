import { useEffect, useState, type FormEvent } from 'react'

import { can, hrApi, type CandidateEntry, type IssuedLink } from '../../api/hr'
import { useHrUser } from '../../components/hrUser'
import { ErrorNote } from '../../components/Layout'

export function Candidates() {
  const user = useHrUser()
  const [term, setTerm] = useState('')
  const [query, setQuery] = useState('')
  const [rows, setRows] = useState<CandidateEntry[] | null>(null)
  const [issued, setIssued] = useState<IssuedLink | null>(null)
  const [error, setError] = useState<string | null>(null)
  const allowed = can(user, 'candidates', 'read')

  useEffect(() => {
    if (!allowed) return
    hrApi.candidates(query).then(setRows).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load candidates.'))
  }, [query, allowed])

  async function issue(candidate: CandidateEntry) {
    const replacing = candidate.link_status === 'active'
    if (replacing && !window.confirm(`Replace ${candidate.candidate_name}'s current link? The old link stops working.`)) return
    try {
      setIssued(await hrApi.issueLink(candidate.id))
      setRows(await hrApi.candidates(query))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not issue the link.')
    }
  }

  if (!allowed) return <p>You do not have access to the candidate list.</p>
  return (
    <>
      <h1>Candidates</h1>
      <form className="filters" onSubmit={(e: FormEvent) => { e.preventDefault(); setQuery(term.trim()) }}>
        <input placeholder="Search by name, email or id" value={term} onChange={(e) => setTerm(e.target.value)} />
        <button type="submit">Search</button>
      </form>
      <ErrorNote message={error} />
      {issued && (
        <div className="card notice" role="status">
          <p><strong>Interview link for {issued.candidate_id}</strong> (valid until {new Date(issued.expires_at).toLocaleString()}).
            Copy it now: it is shown only once and is not stored.</p>
          <input readOnly value={issued.url} onFocus={(e) => e.target.select()} className="link-box" />
          <button type="button" onClick={() => void navigator.clipboard.writeText(issued.url)}>Copy</button>
        </div>
      )}
      <table className="data"><thead><tr><th>Name</th><th>Email</th><th>Id</th><th>Link</th><th /></tr></thead>
        <tbody>{rows?.map((c) => (
          <tr key={c.id}>
            <td>{c.candidate_name}</td><td>{c.email}</td><td>{c.id}</td>
            <td>{c.link_status}{c.link_expires_at && c.link_status === 'active' ? ` until ${new Date(c.link_expires_at).toLocaleDateString()}` : ''}</td>
            <td>{can(user, 'candidates', 'write') && <button className="small" onClick={() => void issue(c)}>
              {c.link_status === 'none' ? 'Issue link' : 'New link'}</button>}</td>
          </tr>
        ))}</tbody>
      </table>
      {rows?.length === 0 && <p className="muted">No candidates match.</p>}
    </>
  )
}
