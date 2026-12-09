import { useState, type FormEvent, type KeyboardEvent } from 'react'

import { InlineError } from '@/components/PageStates'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/input'
import { validate } from '@/lib/validation'

import { questionSchema, QUESTION_MAX } from './questionSchema'

interface ChatComposerProps {
  readonly disabled: boolean
  readonly onSend: (content: string) => void
}

export function ChatComposer({ disabled, onSend }: ChatComposerProps) {
  const [content, setContent] = useState('')
  const [error, setError] = useState<string | null>(null)
  const submit = () => {
    const result = validate(questionSchema, { content })
    setError(result.ok ? null : (result.errors.content ?? null))
    if (!result.ok || disabled) return
    onSend(result.data.content)
    setContent('')
  }
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    submit()
  }
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }
  return (
    <form onSubmit={onSubmit} aria-label="Ask about this deal" className="space-y-2">
      <Textarea
        aria-label="Your question"
        aria-invalid={Boolean(error)}
        placeholder="Ask about this deal. Answers quote their sources."
        value={content}
        onChange={(event) => setContent(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="flex items-center justify-between gap-2">
        <InlineError error={error} />
        <span className="ml-auto text-xs text-ink-muted">
          {content.length}/{QUESTION_MAX}
        </span>
        <Button type="submit" disabled={disabled}>
          {disabled ? 'Answering…' : 'Send'}
        </Button>
      </div>
    </form>
  )
}
