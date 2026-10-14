'use client'

import type { ReactNode } from 'react'

import { HrShell } from '@/components/HrLayout'

/** Every HR page except sign-in: loads the signed-in user or sends the browser to /hr/login. */
export default function HrLayout({ children }: { children: ReactNode }) {
  return <HrShell>{children}</HrShell>
}
