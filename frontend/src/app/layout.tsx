import type { Metadata } from 'next'
import type { ReactNode } from 'react'

import '../index.css'

export const metadata: Metadata = {
  title: 'Grading Interview',
  icons: { icon: '/favicon.svg' },
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  )
}
