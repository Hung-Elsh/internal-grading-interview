import { useEffect, useState, type ReactNode } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'

import { ApiError } from '../api/client'
import { can, hrApi, type HrUser } from '../api/hr'
import { HrUserContext } from './hrUser'

/** Guards every /hr page: loads the signed-in user, or sends the browser to the sign-in page. */
export function HrShell({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<HrUser | null>(null)
  const [error, setError] = useState<string | null>(null)
  const router = useRouter()

  useEffect(() => {
    hrApi.me().then(setUser).catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 401) router.replace('/hr/login')
      else setError(e instanceof Error ? e.message : 'Could not load your account.')
    })
  }, [router])

  async function logout() {
    await hrApi.logout().catch(() => undefined)
    router.replace('/hr/login')
  }

  return (
    <div className="page">
      <header className="page-header hr-header">
        <span className="brand">HR Grading</span>
        <nav>
          <NavItem href="/hr" exact>Answers</NavItem>
          <NavItem href="/hr/candidates">Candidates</NavItem>
          {can(user, 'scoring_jobs', 'read') && <NavItem href="/hr/jobs">AI jobs</NavItem>}
        </nav>
        {user && <span className="muted">{user.user_name} · <button className="link" onClick={() => void logout()}>Sign out</button></span>}
      </header>
      <main className="page-body wide">
        {error && <p className="error" role="alert">{error}</p>}
        {user ? <HrUserContext.Provider value={user}>{children}</HrUserContext.Provider> : !error && <p>Loading…</p>}
      </main>
    </div>
  )
}

function NavItem({ href, exact = false, children }: { href: string; exact?: boolean; children: ReactNode }) {
  const pathname = usePathname()
  const active = exact ? pathname === href : pathname === href || pathname.startsWith(`${href}/`)
  return <Link href={href} className={active ? 'active' : undefined}>{children}</Link>
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card section"><h2>{title}</h2>{children}</section>
}
