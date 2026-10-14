import { describe, expect, it } from 'vitest'

import { pageInfo, parsePage } from './pagination'

describe('pageInfo', () => {
  it('describes a middle page', () => {
    expect(pageInfo(120, 2, 25)).toEqual({ pages: 5, from: 26, to: 50, hasPrev: true, hasNext: true })
  })

  it('handles the last, partial page', () => {
    expect(pageInfo(120, 5, 25)).toEqual({ pages: 5, from: 101, to: 120, hasPrev: true, hasNext: false })
  })

  it('handles an empty list and a page past the end', () => {
    expect(pageInfo(0, 1, 25)).toEqual({ pages: 1, from: 0, to: 0, hasPrev: false, hasNext: false })
    expect(pageInfo(30, 9, 25)).toMatchObject({ pages: 2, hasPrev: true, hasNext: false })
  })
})

describe('parsePage', () => {
  it('accepts positive integers only', () => {
    expect(parsePage('3')).toBe(3)
    for (const raw of [null, '', '0', '-2', '1.5', 'abc']) expect(parsePage(raw)).toBe(1)
  })
})
