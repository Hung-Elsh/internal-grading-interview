'use client'

import { Suspense } from 'react'

import { HrLogin } from '@/views/hr/HrLogin'

// Suspense: the view reads the query string, which a static export resolves in the browser.
export default function Page() {
  return <Suspense><HrLogin /></Suspense>
}
