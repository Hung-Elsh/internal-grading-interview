import type { NextConfig } from 'next'

// Dev: `next dev` proxies /api to the FastAPI server, so calls stay same-origin and the httpOnly
// SameSite=Strict session cookies work (as the Vite proxy did before).
// Production: a static export into build/. Every page is a client component that talks to the
// API, so no Node server is needed; nginx serves the files and proxies /api (see nginx.conf).
const isDev = process.env.NODE_ENV === 'development'

const config: NextConfig = isDev
  ? {
      async rewrites() {
        return [{ source: '/api/:path*', destination: 'http://localhost:8000/api/:path*' }]
      },
    }
  : {
      output: 'export',
      distDir: 'build',
    }

export default config
