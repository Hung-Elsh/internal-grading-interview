/** Client-side checks mirroring the HR API limits (score 1-4, reason required, max length). */

export const MAX_REASON_CHARS = 2_000

export function validateScoreForm(score: number | null, reason: string): string | null {
  if (score === null || !Number.isInteger(score) || score < 1 || score > 4) return 'Choose a score from 1 to 4.'
  return validateReason(reason)
}

export function validateReason(reason: string): string | null {
  const trimmed = reason.trim()
  if (!trimmed) return 'Give a reason.'
  if (trimmed.length > MAX_REASON_CHARS) return `The reason is too long (max ${MAX_REASON_CHARS.toLocaleString()} characters).`
  return null
}
