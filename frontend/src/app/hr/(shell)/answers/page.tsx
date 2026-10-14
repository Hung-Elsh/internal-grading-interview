'use client'

import { Suspense } from 'react'

import { AnswerReview } from '@/views/hr/AnswerReview'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><AnswerReview /></Suspense>
}
