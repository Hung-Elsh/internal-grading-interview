import { useEffect, useState } from 'react'

type Health = {
  status: 'ok' | 'degraded'
  checks: Record<string, 'ok' | 'error'>
}

function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch('/api/health')
      .then((res) => res.json() as Promise<Health>)
      .then(setHealth)
      .catch(() => setError('Backend unreachable'))
  }, [])

  return (
    <main>
      <h1>Internal Grading Interview</h1>
      {error && <p role="alert">{error}</p>}
      {health && (
        <p>
          API: <strong>{health.status}</strong> (
          {Object.entries(health.checks)
            .map(([name, result]) => `${name}: ${result}`)
            .join(', ')}
          )
        </p>
      )}
      {!health && !error && <p>Checking backend…</p>}
    </main>
  )
}

export default App
