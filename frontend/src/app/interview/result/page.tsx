'use client'

import { Suspense } from 'react'

import { ResultPage } from '@/views/ResultPage'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><ResultPage /></Suspense>
}
