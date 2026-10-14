import { describe, expect, it } from 'vitest'

import { routes } from './routes'

describe('routes', () => {
  it('puts ids in the query string, encoded', () => {
    expect(routes.answer('A001')).toBe('/hr/answers?id=A001')
    expect(routes.candidateResult('C 1&x', 'backend-engineer')).toBe('/hr/candidates/result?id=C+1%26x&role=backend-engineer')
    expect(routes.question('sales-executive', 3)).toBe('/interview/question?role=sales-executive&index=3')
    expect(routes.interviewResult('a/b')).toBe('/interview/result?role=a%2Fb')
  })
})
