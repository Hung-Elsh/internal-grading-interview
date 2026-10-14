'use client'

import { Suspense } from 'react'

import { QuestionRoute } from '@/views/QuestionPage'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><QuestionRoute /></Suspense>
}
