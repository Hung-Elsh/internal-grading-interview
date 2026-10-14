import { describe, expect, it } from 'vitest'

import { MAX_AUDIO_BYTES, MAX_TEXT_CHARS, validateAudioFile, validateTextAnswer, validateTranscript } from './answerValidation'

describe('validateTextAnswer', () => {
  it('accepts a normal answer', () => {
    expect(validateTextAnswer('I led the migration.')).toBeNull()
  })

  it('rejects blank answers', () => {
    expect(validateTextAnswer('   \n ')).toMatch(/write your answer/)
  })

  it('rejects answers over the limit, measured after trimming', () => {
    expect(validateTextAnswer('x'.repeat(MAX_TEXT_CHARS))).toBeNull()
    expect(validateTextAnswer('x'.repeat(MAX_TEXT_CHARS + 1))).toMatch(/too long/)
    expect(validateTextAnswer(`  ${'x'.repeat(MAX_TEXT_CHARS)}  `)).toBeNull()
  })
})

describe('validateAudioFile', () => {
  it.each(['a.m4a', 'B.MP3', 'c.wav', 'd.webm'])('accepts %s', (name) => {
    expect(validateAudioFile({ name, size: 1000 })).toBeNull()
  })

  it.each(['a.exe', 'noextension', 'a.m4a.html'])('rejects %s', (name) => {
    expect(validateAudioFile({ name, size: 1000 })).toMatch(/Unsupported/)
  })

  it('rejects missing, empty and oversized files', () => {
    expect(validateAudioFile(null)).toMatch(/choose/)
    expect(validateAudioFile({ name: 'a.m4a', size: 0 })).toMatch(/empty/)
    expect(validateAudioFile({ name: 'a.m4a', size: MAX_AUDIO_BYTES + 1 })).toMatch(/too large/)
  })
})

describe('validateTranscript', () => {
  it('accepts typed speech and rejects blank or oversized text', () => {
    expect(validateTranscript('  I cut scope and shipped on time.  ')).toBeNull()
    expect(validateTranscript('   ')).toMatch(/Type what the candidate says/)
    expect(validateTranscript('x'.repeat(MAX_TEXT_CHARS + 1))).toMatch(/too long/)
  })
})
