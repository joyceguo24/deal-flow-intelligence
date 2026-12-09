import type { ChatCitation } from '@/api/types'

import { citationFor, parseCitationMarkers, readChatCitations } from './citationMarkers'

function cite(key: string, verified = true): ChatCitation {
  return { key, quote: `quote ${key}`, verified, source_id: 's1', title: 'Deck', page: 2, char_start: 1, char_end: 5 }
}

describe('parseCitationMarkers', () => {
  it('returns the text alone when there are no markers', () => {
    expect(parseCitationMarkers('No sources here.')).toEqual([{ type: 'text', text: 'No sources here.' }])
    expect(parseCitationMarkers('')).toEqual([])
  })

  it('splits text and numbered markers in order', () => {
    const parts = parseCitationMarkers('ARR is $2M [K3: "ARR of $2M"] and growing [K1: "up 3x"].')
    expect(parts).toEqual([
      { type: 'text', text: 'ARR is $2M ' },
      { type: 'citation', number: 1, key: 'K3', quote: 'ARR of $2M' },
      { type: 'text', text: ' and growing ' },
      { type: 'citation', number: 2, key: 'K1', quote: 'up 3x' },
      { type: 'text', text: '.' },
    ])
  })

  it('accepts curly quotes, no space after the colon and quotes over several lines', () => {
    const parts = parseCitationMarkers('[K2:“first\nline”][K4:"x"]')
    expect(parts).toEqual([
      { type: 'citation', number: 1, key: 'K2', quote: 'first\nline' },
      { type: 'citation', number: 2, key: 'K4', quote: 'x' },
    ])
  })

  it('leaves malformed markers as text', () => {
    expect(parseCitationMarkers('See [K: "x"] and [S1: "y"] and [K2 "z"]')).toEqual([{ type: 'text', text: 'See [K: "x"] and [S1: "y"] and [K2 "z"]' }])
  })

  it('leaves an unfinished marker (mid-stream) as text', () => {
    expect(parseCitationMarkers('Revenue [K1: "ARR of')).toEqual([{ type: 'text', text: 'Revenue [K1: "ARR of' }])
  })
})

describe('citationFor', () => {
  it('matches by order when the key agrees', () => {
    const citations = [cite('K1'), cite('K1', false)]
    const parts = parseCitationMarkers('[K1: "a"] [K1: "b"]').filter((part) => part.type === 'citation')
    expect(citationFor(citations, parts[0]!)).toBe(citations[0])
    expect(citationFor(citations, parts[1]!)).toBe(citations[1])
  })

  it('falls back to the key when the order does not line up, or null', () => {
    const citations = [cite('K9')]
    const [first, second] = parseCitationMarkers('[K5: "a"] [K9: "b"]').filter((part) => part.type === 'citation')
    expect(citationFor(citations, first!)).toBeNull()
    expect(citationFor(citations, second!)).toBe(citations[0])
  })
})

describe('readChatCitations', () => {
  it('keeps well-formed entries and fills missing fields with null', () => {
    expect(readChatCitations([{ key: 'K1', verified: true, quote: 'q', source_id: 's', title: 't', page: 1, char_start: 0, char_end: 1 }, { key: 'K2' }, 'junk', null, { verified: true }])).toEqual([
      { key: 'K1', quote: 'q', verified: true, source_id: 's', title: 't', page: 1, char_start: 0, char_end: 1 },
      { key: 'K2', quote: '', verified: false, source_id: null, title: null, page: null, char_start: null, char_end: null },
    ])
    expect(readChatCitations({})).toEqual([])
  })
})
