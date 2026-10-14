import { useEffect, useState } from 'react'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'

import { portalApi, type Result } from '../api/portal'
import { ErrorNote, Layout } from '../components/Layout'

export function ResultPage() {
  const params = useSearchParams()
  const roleId = params.get('role') ?? ''
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    portalApi.result(roleId).then(setResult).catch((e: unknown) =>
      setError(e instanceof Error ? e.message : 'Could not load the result.'))
  }, [roleId])

  if (!result) return <Layout title="Result"><ErrorNote message={error} />{!error && <p>Loading…</p>}</Layout>

  return (
    <Layout title={`${result.role_name} interview`}>
      {result.session_status !== 'submitted' && (
        <p>You have not submitted this interview yet. <Link href="/interview">Back to roles</Link></p>
      )}
      {result.session_status === 'submitted' && result.status === 'pending' && (
        <p className="success">Your answers were received. HR is reviewing them; this page will show the result once it is ready.</p>
      )}
      {result.status === 'published' && (
        <div className="card result">
          <p><strong>Result:</strong> {result.outcome === 'advanced' ? 'You are moving to the next stage' : 'Not moving forward'}</p>
          {result.reason && <p><strong>Reason:</strong> {result.reason}</p>}
          {result.published_at && <p className="muted">Published {new Date(result.published_at).toLocaleString()}</p>}
        </div>
      )}
      <p><Link href="/interview">← All roles</Link></p>
    </Layout>
  )
}
