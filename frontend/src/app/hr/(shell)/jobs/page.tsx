'use client'

import { Suspense } from 'react'

import { Jobs } from '@/views/hr/Jobs'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><Jobs /></Suspense>
}
