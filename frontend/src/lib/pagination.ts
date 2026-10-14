/** Pager figures for a server-paginated list ("Showing 26–50 of 120 · page 2 of 5"). */

export type PageInfo = { pages: number; from: number; to: number; hasPrev: boolean; hasNext: boolean }

export function pageInfo(total: number, page: number, pageSize: number): PageInfo {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const from = total === 0 ? 0 : Math.min(total, (page - 1) * pageSize + 1)
  const to = Math.min(total, page * pageSize)
  return { pages, from, to: Math.max(from, to), hasPrev: page > 1, hasNext: page < pages }
}

/** Page number from the URL: a positive integer, else 1. */
export function parsePage(raw: string | null): number {
  const page = Number(raw)
  return Number.isInteger(page) && page >= 1 ? page : 1
}
