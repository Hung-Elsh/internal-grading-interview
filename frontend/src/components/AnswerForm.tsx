import { useState, type FormEvent } from 'react'

import type { AnswerInput } from '../api/portal'
import { AUDIO_EXTENSIONS, MAX_TEXT_CHARS, validateAudioFile, validateTextAnswer } from '../lib/answerValidation'
import { ErrorNote } from './Layout'

type Props = {
  initialText: string
  saving: boolean
  onSubmit: (input: AnswerInput) => void
  onChange: () => void // content changed: the next submit is a new attempt (new idempotency key)
}

export function AnswerForm({ initialText, saving, onSubmit, onChange }: Props) {
  const [mode, setMode] = useState<'text' | 'audio'>('text')
  const [text, setText] = useState(initialText)
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)

  function submit(event: FormEvent) {
    event.preventDefault()
    const problem = mode === 'text' ? validateTextAnswer(text) : validateAudioFile(file)
    setError(problem)
    if (problem) return
    onSubmit(mode === 'text' ? { kind: 'text', text } : { kind: 'audio', file: file as File })
  }

  function switchMode(next: 'text' | 'audio') {
    setMode(next)
    setError(null)
    onChange()
  }

  return (
    <form onSubmit={submit} className="answer-form">
      <div className="tabs" role="tablist">
        <button type="button" role="tab" aria-selected={mode === 'text'} onClick={() => switchMode('text')}>Write</button>
        <button type="button" role="tab" aria-selected={mode === 'audio'} onClick={() => switchMode('audio')}>Upload audio</button>
      </div>
      {mode === 'text' ? (
        <label>
          Your answer
          <textarea rows={10} value={text} maxLength={MAX_TEXT_CHARS + 500}
            onChange={(e) => { setText(e.target.value); onChange() }} />
          <span className="muted">{text.trim().length.toLocaleString()} / {MAX_TEXT_CHARS.toLocaleString()}</span>
        </label>
      ) : (
        <label>
          Audio recording ({AUDIO_EXTENSIONS.join(', ')}, max 25 MB)
          <input type="file" accept={AUDIO_EXTENSIONS.join(',')}
            onChange={(e) => { setFile(e.target.files?.[0] ?? null); onChange() }} />
        </label>
      )}
      <ErrorNote message={error} />
      <button type="submit" disabled={saving}>{saving ? 'Saving…' : 'Save answer'}</button>
    </form>
  )
}
