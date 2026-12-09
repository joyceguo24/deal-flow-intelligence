import { createSseParser } from './sse'

function parseAll(chunks: readonly string[]) {
  const parser = createSseParser()
  return [...chunks.flatMap((chunk) => parser.push(chunk)), ...parser.flush()]
}

const STREAM = 'event: token\ndata: {"text":"Hel"}\n\nevent: token\ndata: {"text":"lo"}\n\nevent: done\ndata: {"message_id":"m1"}\n\n'
const EXPECTED = [
  { event: 'token', data: '{"text":"Hel"}' },
  { event: 'token', data: '{"text":"lo"}' },
  { event: 'done', data: '{"message_id":"m1"}' },
]

describe('createSseParser', () => {
  it('parses whole events', () => {
    expect(parseAll([STREAM])).toEqual(EXPECTED)
  })

  it('parses the same events however the stream is split', () => {
    for (let size = 1; size <= 12; size += 1) {
      const chunks = STREAM.match(new RegExp(`[\\s\\S]{1,${size}}`, 'g')) ?? []
      expect(parseAll(chunks)).toEqual(EXPECTED)
    }
  })

  it('handles an event split in the middle of a field name and of its data', () => {
    const parser = createSseParser()
    expect(parser.push('eve')).toEqual([])
    expect(parser.push('nt: citations\nda')).toEqual([])
    expect(parser.push('ta: [{"key":')).toEqual([])
    expect(parser.push('"K1"}]\n')).toEqual([])
    expect(parser.push('\n')).toEqual([{ event: 'citations', data: '[{"key":"K1"}]' }])
  })

  it('accepts CRLF and CR line endings, including a CRLF split across chunks', () => {
    expect(parseAll(['event: token\r', '\ndata: {"text":"a"}\r\n\r', '\n'])).toEqual([{ event: 'token', data: '{"text":"a"}' }])
    expect(parseAll(['event: token\rdata: x\r\r'])).toEqual([{ event: 'token', data: 'x' }])
  })

  it('joins several data lines with a newline', () => {
    expect(parseAll(['data: one\ndata: two\n\n'])).toEqual([{ event: 'message', data: 'one\ntwo' }])
  })

  it('ignores comments, unknown fields and events without data', () => {
    expect(parseAll([': keep-alive\n\nid: 7\nretry: 100\nevent: ping\n\nevent: token\ndata:x\n\n'])).toEqual([{ event: 'token', data: 'x' }])
  })

  it('keeps a value after "data:" with no space, and a field with no colon', () => {
    expect(parseAll(['data\ndata:a:b\n\n'])).toEqual([{ event: 'message', data: '\na:b' }])
  })

  it('returns a final event that had no trailing blank line on flush', () => {
    const parser = createSseParser()
    expect(parser.push('event: done\ndata: {}')).toEqual([])
    expect(parser.flush()).toEqual([{ event: 'done', data: '{}' }])
    expect(parser.flush()).toEqual([])
  })

  it('drops a trailing carriage return at the end of the stream', () => {
    expect(parseAll(['data: x\r'])).toEqual([{ event: 'message', data: 'x' }])
  })
})
