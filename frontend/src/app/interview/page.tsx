'use client'

import { Suspense } from 'react'

import { InterviewEntry } from '@/views/InterviewEntry'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><InterviewEntry /></Suspense>
}
