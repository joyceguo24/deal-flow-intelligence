import type { ReactNode } from 'react'

import type { Message } from '@/api/types'
import { cn } from '@/lib/cn'
import { formatDateTime } from '@/lib/format'

import { AnswerText } from './AnswerText'
import { readChatCitations } from './citationMarkers'
import type { LiveTurn } from './useChatStream'

function Bubble({ role, children, failed = false }: { readonly role: string; readonly children: ReactNode; readonly failed?: boolean }) {
  const mine = role === 'user'
  return (
    <li className={cn('flex', mine ? 'justify-end' : 'justify-start')} data-role={role}>
      <div
        className={cn(
          'max-w-[85%] rounded-lg px-4 py-2',
          mine ? 'bg-brand-soft text-ink' : 'border border-paper-line bg-paper',
          failed && 'border-red-200 bg-red-50 text-red-900',
        )}
      >
        <span className="sr-only">{mine ? 'You:' : 'Assistant:'}</span>
        {children}
      </div>
    </li>
  )
}

function StoredMessage({ message }: { readonly message: Message }) {
  if (message.role === 'user') {
    return (
      <Bubble role="user">
        <p className="whitespace-pre-wrap text-sm">{message.content}</p>
      </Bubble>
    )
  }
  return (
    <Bubble role="assistant" failed={message.status === 'failed'}>
      <AnswerText text={message.content} citations={readChatCitations(message.citations)} />
      <p className="mt-1 text-[11px] text-ink-faint">{formatDateTime(message.created_at)}</p>
    </Bubble>
  )
}

function LiveMessages({ turn }: { readonly turn: LiveTurn }) {
  return (
    <>
      <Bubble role="user">
        <p className="whitespace-pre-wrap text-sm">{turn.question}</p>
      </Bubble>
      {turn.answer || turn.status === 'streaming' ? (
        <Bubble role="assistant">
          {turn.answer ? <AnswerText text={turn.answer} citations={turn.citations} pending={turn.status === 'streaming' && turn.citations.length === 0} /> : null}
          {turn.status === 'streaming' ? (
            <p role="status" className="text-xs text-ink-muted">
              {turn.answer ? 'Writing…' : 'Searching the sources…'}
            </p>
          ) : null}
        </Bubble>
      ) : null}
    </>
  )
}

export function MessageList({ messages, turn }: { readonly messages: readonly Message[]; readonly turn: LiveTurn | null }) {
  return (
    <ol aria-label="Messages" aria-live="polite" className="space-y-3">
      {messages.map((message) => (
        <StoredMessage key={message.id} message={message} />
      ))}
      {turn ? <LiveMessages turn={turn} /> : null}
    </ol>
  )
}
