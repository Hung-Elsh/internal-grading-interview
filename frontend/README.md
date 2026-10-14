# frontend

Next.js 16 (App Router, static export) for the candidate area (`/interview`) and the HR area (`/hr`).

- `src/app/`: routes (thin files that render a view)
- `src/views/`: page components
- `src/components/`, `src/api/`, `src/lib/`: shared UI, the API client, helpers and their tests

Commands: `npm run dev` (port 5173, proxies `/api` to :8000) · `npm test` · `npm run lint` · `npm run build` (writes the static export to `build/`).

Setup, running and Docker are covered in the [root README](../README.md); the architecture is in [STRUCTURE.md](../STRUCTURE.md).
