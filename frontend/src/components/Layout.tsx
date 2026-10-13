import type { ReactNode } from 'react'

export function Layout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="page">
      <header className="page-header">
        <span className="brand">Interview Portal</span>
      </header>
      <main className="page-body">
        <h1>{title}</h1>
        {children}
      </main>
    </div>
  )
}

export function ErrorNote({ message }: { message: string | null }) {
  return message ? <p className="error" role="alert">{message}</p> : null
}
