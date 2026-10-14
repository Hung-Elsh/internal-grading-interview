'use client'

import { useRouter } from 'next/navigation'
import { useEffect } from 'react'

/** Unknown URLs go to the candidate entry, as before. */
export default function NotFound() {
  const router = useRouter()
  useEffect(() => { router.replace('/interview') }, [router])
  return null
}
