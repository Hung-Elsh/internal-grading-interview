'use client'

import { Suspense } from 'react'

import { Candidates } from '@/views/hr/Candidates'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><Candidates /></Suspense>
}
