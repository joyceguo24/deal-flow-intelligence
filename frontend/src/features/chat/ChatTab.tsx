import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { createConversation, getConversation, listConversations } from '@/api/chat'
import { queryKeys } from '@/api/queryKeys'
import type { Conversation } from '@/api/types'
import { EmptyState, ErrorState, InlineError, LoadingState } from '@/components/PageStates'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/cn'
import { formatDateTime } from '@/lib/format'

import { ChatComposer } from './ChatComposer'
import { MessageList } from './MessageList'
import { useChatStream } from './useChatStream'

function ConversationView({ dealId, conversationId }: { readonly dealId: string; readonly conversationId: string }) {
  const conversation = useQuery({
    queryKey: queryKeys.conversation(conversationId),
    queryFn: ({ signal }) => getConversation(conversationId, signal),
  })
  const chat = useChatStream(dealId, conversationId)
  if (conversation.isPending) return <LoadingState label="Loading the conversation…" />
  if (!conversation.data) return <ErrorState error={conversation.error} title="Could not load this conversation." onRetry={() => void conversation.refetch()} />
  const empty = conversation.data.messages.length === 0 && !chat.turn
  return (
    <div className="flex min-h-[420px] flex-col gap-4">
      <div className="flex-1 space-y-3">
        {empty ? <p className="text-sm text-ink-muted">Ask anything about this deal. Answers cite the deal's sources.</p> : null}
        <MessageList messages={conversation.data.messages} turn={chat.turn} />
        {chat.turn?.error ? <InlineError error={chat.turn.error} /> : null}
      </div>
      <ChatComposer disabled={chat.sending} onSend={(content) => void chat.send(content)} />
    </div>
  )
}

interface ConversationListProps {
  readonly conversations: readonly Conversation[]
  readonly selected: string | null
  readonly onSelect: (id: string) => void
}

function ConversationList({ conversations, selected, onSelect }: ConversationListProps) {
  return (
    <ul aria-label="Your conversations" className="space-y-1">
      {conversations.map((conversation) => (
        <li key={conversation.id}>
          <button
            type="button"
            aria-current={conversation.id === selected ? 'true' : undefined}
            onClick={() => onSelect(conversation.id)}
            className={cn('w-full rounded px-3 py-2 text-left text-sm hover:bg-paper-sunk', conversation.id === selected && 'bg-brand-soft text-brand')}
          >
            <span className="block truncate font-medium">{conversation.title}</span>
            <span className="block text-xs text-ink-muted">{formatDateTime(conversation.created_at)}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function useNewConversation(dealId: string, onCreated: (id: string) => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => createConversation(dealId),
    onSuccess: (conversation) => {
      queryClient.setQueryData<Conversation[]>(queryKeys.conversations(dealId), (list) => [conversation, ...(list ?? [])])
      onCreated(conversation.id)
    },
  })
}

export function ChatTab({ dealId }: { readonly dealId: string }) {
  const [chosen, setChosen] = useState<string | null>(null)
  const conversations = useQuery({ queryKey: queryKeys.conversations(dealId), queryFn: ({ signal }) => listConversations(dealId, signal) })
  const create = useNewConversation(dealId, setChosen)
  if (conversations.isPending) return <LoadingState label="Loading conversations…" />
  if (!conversations.data) return <ErrorState error={conversations.error} title="Could not load your conversations." onRetry={() => void conversations.refetch()} />
  const selected = chosen ?? conversations.data[0]?.id ?? null
  return (
    <div className="grid grid-cols-[240px_1fr] gap-6">
      <aside className="space-y-3">
        <Button className="w-full" onClick={() => create.mutate()} disabled={create.isPending}>
          New conversation
        </Button>
        <InlineError error={create.error} />
        <ConversationList conversations={conversations.data} selected={selected} onSelect={setChosen} />
      </aside>
      {selected ? (
        <ConversationView key={selected} dealId={dealId} conversationId={selected} />
      ) : (
        <EmptyState title="No conversations yet">Start one to ask questions about this deal.</EmptyState>
      )}
    </div>
  )
}
