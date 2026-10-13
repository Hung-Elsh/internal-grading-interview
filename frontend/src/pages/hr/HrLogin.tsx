import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { hrApi } from '../../api/hr'
import { ErrorNote, Layout } from '../../components/Layout'

export function HrLogin() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const navigate = useNavigate()

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await hrApi.login(email, password)
      navigate('/hr', { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sign-in failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Layout title="HR sign-in">
      <form className="answer-form narrow" onSubmit={(e) => void submit(e)}>
        <label>Email<input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        <ErrorNote message={error} />
        <button type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </Layout>
  )
}
