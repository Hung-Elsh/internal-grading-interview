/**
 * The magic-link token lives in the URL fragment (#t=...), which browsers never send to the
 * server. Read it once, then remove it from the address bar and history immediately.
 */
export function takeTokenFromHash(location: Location = window.location, history: History = window.history): string | null {
  const params = new URLSearchParams(location.hash.replace(/^#/, ''))
  const token = params.get('t')
  if (token === null) return null
  history.replaceState(history.state, '', location.pathname + location.search)
  return token.trim() || null
}
