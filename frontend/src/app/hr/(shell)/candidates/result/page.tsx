'use client'

import { Suspense } from 'react'

import { CandidateResult } from '@/views/hr/CandidateResult'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><CandidateResult /></Suspense>
}
