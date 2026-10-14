import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { can, hrApi, type HrUser } from '../api/hr'
import { HrUserContext } from './hrUser'

/** Guards every /hr page: loads the signed-in user, or sends the browser to the sign-in page. */
export function HrShell() {
  const [user, setUser] = useState<HrUser | null>(null)
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()

  useEffect(() => {
    hrApi.me().then(setUser).catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 401) navigate('/hr/login', { replace: true })
      else setError(e instanceof Error ? e.message : 'Could not load your account.')
    })
  }, [navigate])

  async function logout() {
    await hrApi.logout().catch(() => undefined)
    navigate('/hr/login', { replace: true })
  }

  return (
    <div className="page">
      <header className="page-header hr-header">
        <span className="brand">HR Grading</span>
        <nav>
          <NavLink to="/hr" end>Answers</NavLink>
          <NavLink to="/hr/candidates">Candidates</NavLink>
          {can(user, 'scoring_jobs', 'read') && <NavLink to="/hr/jobs">AI jobs</NavLink>}
        </nav>
        {user && <span className="muted">{user.user_name} · <button className="link" onClick={() => void logout()}>Sign out</button></span>}
      </header>
      <main className="page-body wide">
        {error && <p className="error" role="alert">{error}</p>}
        {user ? <HrUserContext.Provider value={user}><Outlet /></HrUserContext.Provider> : !error && <p>Loading…</p>}
      </main>
    </div>
  )
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card section"><h2>{title}</h2>{children}</section>
}
