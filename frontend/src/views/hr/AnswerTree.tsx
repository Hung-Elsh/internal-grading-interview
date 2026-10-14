import { useEffect, useState, type FormEvent } from 'react'
import Link from 'next/link'
import { usePathname, useRouter, useSearchParams } from 'next/navigation'

import { hrApi, type TreeRole } from '../../api/hr'
import { Dropdown } from '../../components/Dropdown'
import { JobBadge } from '../../components/JobBadge'
import { ErrorNote } from '../../components/Layout'
import { groupAnswers, type AnswerSubgroup, type GroupBy } from '../../lib/answerGrouping'
import { routes } from '../../lib/routes'

const GROUP_OPTIONS: { value: GroupBy; label: string }[] = [
  { value: 'role', label: 'Role → candidate' },
  { value: 'candidate', label: 'Candidate → role' },
]

function Subgroup({ sub }: { sub: AnswerSubgroup }) {
  return (
    <details className="tree-candidate">
      <summary>
        {sub.title} <span className="muted">· {sub.meta}</span>{' '}
        <Link href={routes.candidateResult(sub.candidateId, sub.roleId)}>result</Link>
      </summary>
      <ul className="tree-answers">
        {sub.answers.map((a) => (
          <li key={a.answer_id}>
            <Link href={routes.answer(a.answer_id)}>Q{a.position} · {a.question_id}</Link>
            <span className="muted"> {a.answer_type}</span>
            <span className="muted"> · AI suggests <strong>{a.suggested_score ?? '–'}</strong></span>
            {a.job_status && <JobBadge status={a.job_status} />}
            <span className={a.score === null ? 'badge pending' : 'badge'}>HR {a.score ?? 'unscored'}</span>
          </li>
        ))}
      </ul>
    </details>
  )
}

/** All counted answers in two levels. Search, grouping and filters live in the URL so a reload keeps them. */
export function AnswerTree() {
  const params = useSearchParams()
  const router = useRouter()
  const pathname = usePathname()
  const [tree, setTree] = useState<TreeRole[] | null>(null)
  const [roles, setRoles] = useState<{ role_id: string; role_name: string }[]>([])
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState(params.get('q') ?? '')
  const role = params.get('role') ?? ''
  const q = params.get('q') ?? ''
  const unscored = params.get('unscored') === 'true'
  const groupBy: GroupBy = params.get('group') === 'candidate' ? 'candidate' : 'role'
  const activeFilters = [role, unscored].filter(Boolean).length

  useEffect(() => { hrApi.roles().then(setRoles).catch(() => setRoles([])) }, [])
  useEffect(() => {
    hrApi.tree({ role, q, unscored }).then(setTree).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load answers.'))
  }, [role, q, unscored])

  function update(next: Record<string, string>) {
    const merged = new URLSearchParams(params)
    Object.entries(next).forEach(([k, v]) => (v ? merged.set(k, v) : merged.delete(k)))
    router.replace(`${pathname}?${merged}`)
  }

  const groups = tree ? groupAnswers(tree, groupBy) : null
  return (
    <>
      <h1>Interview answers</h1>
      <form className="toolbar" onSubmit={(e: FormEvent) => { e.preventDefault(); update({ q: search.trim() }) }}>
        <input placeholder="Search candidate name or email" value={search} onChange={(e) => setSearch(e.target.value)} />
        <button type="submit">Search</button>
        <Dropdown label={`Group by: ${GROUP_OPTIONS.find((o) => o.value === groupBy)?.label}`}>
          <fieldset role="radiogroup" aria-label="Group by">
            {GROUP_OPTIONS.map((o) => (
              <label key={o.value} className="option">
                <input type="radio" name="group" checked={groupBy === o.value}
                  onChange={() => update({ group: o.value === 'role' ? '' : o.value })} /> {o.label}
              </label>
            ))}
          </fieldset>
        </Dropdown>
        <Dropdown label={activeFilters ? `Filters (${activeFilters})` : 'Filters'}>
          <label className="option">Role
            <select value={role} onChange={(e) => update({ role: e.target.value })}>
              <option value="">All roles</option>
              {roles.map((r) => <option key={r.role_id} value={r.role_id}>{r.role_name}</option>)}
            </select>
          </label>
          <label className="option">
            <input type="checkbox" checked={unscored} onChange={(e) => update({ unscored: e.target.checked ? 'true' : '' })} />
            Unscored only
          </label>
          {activeFilters > 0 && <button type="button" className="link" onClick={() => update({ role: '', unscored: '' })}>Clear filters</button>}
        </Dropdown>
      </form>
      <ErrorNote message={error} />
      {groups?.length === 0 && <p className="muted">No answers match these filters.</p>}
      {groups?.map((g) => (
        <details key={g.key} open className="tree-role">
          <summary><strong>{g.title}</strong> <span className="muted">· {g.meta}</span></summary>
          {g.subgroups.map((sub) => <Subgroup key={sub.key} sub={sub} />)}
        </details>
      ))}
    </>
  )
}
