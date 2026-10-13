import { describe, expect, it } from 'vitest'

import { MAX_REASON_CHARS, validateReason, validateScoreForm } from './scoreValidation'

describe('validateScoreForm', () => {
  it.each([1, 2, 3, 4])('accepts score %i with a reason', (score) => {
    expect(validateScoreForm(score, 'Clear contribution')).toBeNull()
  })

  it.each([null, 0, 5, 2.5])('rejects score %s', (score) => {
    expect(validateScoreForm(score, 'reason')).toMatch(/1 to 4/)
  })

  it('requires a reason', () => {
    expect(validateScoreForm(3, '   ')).toMatch(/reason/)
  })
})

describe('validateReason', () => {
  it('enforces the maximum length after trimming', () => {
    expect(validateReason('x'.repeat(MAX_REASON_CHARS))).toBeNull()
    expect(validateReason('x'.repeat(MAX_REASON_CHARS + 1))).toMatch(/too long/)
  })
})
