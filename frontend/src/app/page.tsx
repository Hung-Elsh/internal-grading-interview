'use client'

import { useRouter } from 'next/navigation'
import { useEffect } from 'react'

/** The app has no home page: candidates start at /interview. */
export default function Home() {
  const router = useRouter()
  useEffect(() => { router.replace('/interview') }, [router])
  return null
}
