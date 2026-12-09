import { screen, waitFor, within } from '@testing-library/react'

import type { Message } from '@/api/types'
import { conversation, IDS, source } from '@/test/fixtures'
import { apiError, mockApi, pending, reply, sequence } from '@/test/mockApi'
import { renderWithViewer } from '@/test/renderWithViewer'
import { controlledSse, sseEvent, sseResponse } from '@/test/sse'

import { ChatTab } from './ChatTab'
import { ENDED_EARLY, readAnswerStream } from './streamAnswer'

const CONVERSATIONS = `GET /deals/${IDS.deal}/conversations`
const DETAIL = `GET /conversations/${IDS.conversation}`
const SEND = `POST /conversations/${IDS.conversation}/messages`

const VERIFIED = { key: 'K1', quote: 'ARR of $2.1M', verified: true, source_id: IDS.source, title: 'Acme pitch deck', page: 1, char_start: 11, char_end: 23 }
const UNVERIFIED = { key: 'K2', quote: 'profitable', verified: false, source_id: null, title: null, page: null, char_start: null, char_end: null }
const ANSWER = 'ARR is $2.1M [K1: "ARR of $2.1M"] and it is profitable [K2: "profitable"].'

function message(overrides: Partial<Message>): Message {
  return { id: 'msg', role: 'assistant', content: '', citations: [], status: 'complete', created_at: '2026-11-20T10:00:00Z', ...overrides }
}

const STORED = conversation({
  messages: [
    message({ id: 'q1', role: 'user', content: 'What is the ARR?' }),
    message({ id: 'a1', content: ANSWER, citations: [VERIFIED, UNVERIFIED] }),
  ],
})

function stream(events: readonly string[]) {
  const text = events.join('')
  // Split into small, uneven pieces, as a network would.
  const chunks = text.match(/[\s\S]{1,7}/g) ?? []
  return () => sseResponse(chunks)
}

async function ask(user: ReturnType<typeof renderWithViewer>['user'], question: string) {
  await user.type(await screen.findByLabelText('Your question'), question)
  await user.click(screen.getByRole('button', { name: 'Send' }))
}

describe('ChatTab', () => {
  it('lists conversations and shows the newest one', async () => {
    mockApi({ [CONVERSATIONS]: [STORED], [DETAIL]: STORED })
    renderWithViewer(<ChatTab dealId={IDS.deal} />)
    expect(await screen.findByRole('button', { name: /What is the ARR\?/ })).toHaveAttribute('aria-current', 'true')
    const messages = await screen.findByRole('list', { name: 'Messages' })
    expect(within(messages).getByText('What is the ARR?')).toBeInTheDocument()
  })

  it('renders stored citation markers as numbered chips, verified or not', async () => {
    mockApi({ [CONVERSATIONS]: [STORED], [DETAIL]: STORED, [`GET /sources/${IDS.source}`]: source() })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    const first = await screen.findByRole('button', { name: /^Citation 1: Verified quote from Acme pitch deck, page 1/ })
    const second = screen.getByRole('button', { name: /^Citation 2: Unverified/ })
    expect(first).toHaveAttribute('data-verified', 'true')
    expect(second).toHaveAttribute('data-verified', 'false')
    expect(second).toHaveTextContent('unverified')
    expect(second).toBeDisabled()
    expect(screen.queryByText(/\[K1:/)).toBeNull()

    await user.click(first)
    const viewer = await screen.findByRole('dialog', { name: 'Source' })
    expect(await within(viewer).findByLabelText('Cited passage')).toHaveTextContent('ARR of $2.1M')
  })

  it('creates a conversation', async () => {
    const created = conversation({ id: 'v2', title: 'New conversation' })
    const api = mockApi({ [CONVERSATIONS]: [], [`POST /deals/${IDS.deal}/conversations`]: reply(201, created), 'GET /conversations/v2': created })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    expect(await screen.findByText('No conversations yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'New conversation' }))
    expect(await screen.findByText(/Ask anything about this deal/)).toBeInTheDocument()
    expect(api.callsTo(`POST /deals/${IDS.deal}/conversations`)[0]?.headers['X-Requested-With']).toBe('vci')
  })

  it('streams tokens, then citations, then shows the stored answer', async () => {
    const live = controlledSse()
    const api = mockApi({
      [CONVERSATIONS]: [conversation()],
      [DETAIL]: sequence(conversation(), STORED),
      [SEND]: () => live.response(),
    })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    await ask(user, 'What is the ARR?')

    expect(await screen.findByText('Searching the sources…')).toBeInTheDocument()
    live.write(sseEvent('token', { text: 'ARR is $2.1M [K1: "ARR' }))
    expect(await screen.findByText(/ARR is \$2\.1M \[K1: "ARR/)).toBeInTheDocument()
    live.write(sseEvent('token', { text: ' of $2.1M"] and it is profitable [K2: "profitable"].' }).slice(0, 20))
    live.write(sseEvent('token', { text: ' of $2.1M"] and it is profitable [K2: "profitable"].' }).slice(20))
    const chip = await screen.findByRole('button', { name: /^Citation 1: Checking/ })
    expect(chip).toHaveAttribute('data-verified', 'pending')
    expect(screen.getByRole('button', { name: 'Answering…' })).toBeDisabled()

    live.write(sseEvent('citations', [VERIFIED, UNVERIFIED]))
    expect(await screen.findByRole('button', { name: /^Citation 2: Unverified/ })).toHaveAttribute('data-verified', 'false')
    live.write(sseEvent('done', { message_id: 'a1' }))
    live.close()

    await waitFor(() => expect(screen.queryByText('Writing…')).toBeNull())
    expect(await screen.findByRole('button', { name: 'Send' })).toBeEnabled()
    expect(screen.getAllByText('What is the ARR?').length).toBeGreaterThan(0)
    const call = api.callsTo(SEND)[0]
    expect(call?.json).toEqual({ content: 'What is the ARR?' })
    expect(call?.headers['X-Requested-With']).toBe('vci')
    expect(call?.headers.Accept).toBe('text/event-stream')
    expect(call?.credentials).toBe('same-origin')
  })

  it('shows the stored failure when the server reports an error in the stream', async () => {
    const failed = conversation({ messages: [message({ id: 'q', role: 'user', content: 'Why?' }), message({ id: 'a', content: 'The answer could not be completed. Try again in a moment.', status: 'failed' })] })
    mockApi({
      [CONVERSATIONS]: [conversation()],
      [DETAIL]: sequence(conversation(), failed),
      [SEND]: stream([sseEvent('token', { text: 'Partial' }), sseEvent('error', { message: 'The answer could not be completed. Try again in a moment.' })]),
    })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    await ask(user, 'Why?')
    expect(await screen.findByText('The answer could not be completed. Try again in a moment.')).toBeInTheDocument()
    expect(screen.queryByText('Partial')).toBeNull()
  })

  it('shows the refusal when the question is rejected before streaming', async () => {
    mockApi({
      [CONVERSATIONS]: [conversation()],
      [DETAIL]: conversation(),
      [SEND]: apiError(429, 'You have sent too many messages this hour. Try again later.'),
    })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    await ask(user, 'Hello')
    expect(await screen.findByText('You have sent too many messages this hour. Try again later.')).toBeInTheDocument()
    expect(screen.getByText('Hello')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled()
  })

  it('reports a stream that ends without done', async () => {
    mockApi({ [CONVERSATIONS]: [conversation()], [DETAIL]: conversation(), [SEND]: stream([sseEvent('token', { text: 'Half an answer' })]) })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    await ask(user, 'Hello')
    expect(await screen.findByText(ENDED_EARLY)).toBeInTheDocument()
    expect(screen.getByText('Half an answer')).toBeInTheDocument()
  })

  it('validates the question before sending', async () => {
    const api = mockApi({ [CONVERSATIONS]: [conversation()], [DETAIL]: conversation() })
    const { user } = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    await user.click(await screen.findByRole('button', { name: 'Send' }))
    expect(screen.getByText('Type a question.')).toBeInTheDocument()
    expect(api.callsTo(SEND)).toHaveLength(0)
  })

  it('shows loading and error states', async () => {
    mockApi({ [CONVERSATIONS]: pending() })
    const first = renderWithViewer(<ChatTab dealId={IDS.deal} />)
    expect(await screen.findByText('Loading conversations…')).toBeInTheDocument()
    first.unmount()
    mockApi({ [CONVERSATIONS]: apiError(500, 'Database down.') })
    renderWithViewer(<ChatTab dealId={IDS.deal} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Database down.')
  })
})

describe('readAnswerStream', () => {
  it('dispatches events in order and ignores unknown ones and anything after done', async () => {
    const seen: string[] = []
    const response = sseResponse([
      sseEvent('ping', {}),
      'event: token\ndata: not json\n\n',
      sseEvent('token', { text: 'a' }),
      sseEvent('citations', [{ key: 'K1' }]),
      sseEvent('done', {}),
      sseEvent('token', { text: 'late' }),
    ])
    await readAnswerStream(response.body!, {
      onToken: (text) => seen.push(`token:${text}`),
      onCitations: (citations) => seen.push(`citations:${citations.length}`),
      onDone: (id) => seen.push(`done:${id}`),
      onError: (text) => seen.push(`error:${text}`),
      onIncomplete: (text) => seen.push(`incomplete:${text}`),
    })
    expect(seen).toEqual(['token:a', 'citations:1', 'done:null'])
  })

  it('uses a fallback message for an error event without one', async () => {
    const onError = vi.fn()
    await readAnswerStream(sseResponse(['event: error\ndata: {}']).body!, { onToken: vi.fn(), onCitations: vi.fn(), onDone: vi.fn(), onError, onIncomplete: vi.fn() })
    expect(onError).toHaveBeenCalledWith('The answer could not be completed. Try again in a moment.')
  })
})
