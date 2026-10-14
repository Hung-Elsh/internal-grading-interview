'use client'

import { Suspense } from 'react'

import { AnswerTree } from '@/views/hr/AnswerTree'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><AnswerTree /></Suspense>
}
