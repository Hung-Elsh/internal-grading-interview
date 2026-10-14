/** Client-side checks mirroring the API limits, so candidates get instant feedback. */

export const MAX_TEXT_CHARS = 10_000
export const MAX_AUDIO_BYTES = 25 * 1024 * 1024
export const AUDIO_EXTENSIONS = ['.m4a', '.mp3', '.wav', '.webm'] as const

export function validateTextAnswer(text: string): string | null {
  const trimmed = text.trim()
  if (!trimmed) return 'Please write your answer before submitting.'
  if (trimmed.length > MAX_TEXT_CHARS) return `Your answer is too long (max ${MAX_TEXT_CHARS.toLocaleString()} characters).`
  return null
}

export function validateAudioFile(file: { name: string; size: number } | null): string | null {
  if (!file) return 'Please choose an audio file.'
  const dot = file.name.lastIndexOf('.')
  const extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : ''
  if (!(AUDIO_EXTENSIONS as readonly string[]).includes(extension)) {
    return `Unsupported file type. Use ${AUDIO_EXTENSIONS.join(', ')}.`
  }
  if (file.size === 0) return 'The selected file is empty.'
  if (file.size > MAX_AUDIO_BYTES) return `The file is too large (max ${MAX_AUDIO_BYTES / (1024 * 1024)} MB).`
  return null
}

/** HR transcript of an audio answer: same limit as a typed answer, since it is scored the same way. */
export function validateTranscript(text: string): string | null {
  const trimmed = text.trim()
  if (!trimmed) return 'Type what the candidate says before saving.'
  if (trimmed.length > MAX_TEXT_CHARS) return `The transcript is too long (max ${MAX_TEXT_CHARS.toLocaleString()} characters).`
  return null
}
