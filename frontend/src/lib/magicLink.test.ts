import { describe, expect, it, vi } from 'vitest'

import { takeTokenFromHash } from './magicLink'

function fakeLocation(hash: string): Location {
  return { hash, pathname: '/interview', search: '' } as Location
}

describe('takeTokenFromHash', () => {
  it('returns the token and strips it from the address bar', () => {
    const history = { state: null, replaceState: vi.fn() } as unknown as History

    expect(takeTokenFromHash(fakeLocation('#t=abc123'), history)).toBe('abc123')
    expect(history.replaceState).toHaveBeenCalledWith(null, '', '/interview')
  })

  it('returns null and leaves history alone when there is no token', () => {
    const history = { state: null, replaceState: vi.fn() } as unknown as History

    expect(takeTokenFromHash(fakeLocation(''), history)).toBeNull()
    expect(history.replaceState).not.toHaveBeenCalled()
  })
})
