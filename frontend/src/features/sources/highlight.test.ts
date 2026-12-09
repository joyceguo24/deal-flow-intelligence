import { pageAt, splitHighlight } from './highlight'

describe('splitHighlight', () => {
  const text = 'Slide one. ARR of $2.1M and growing.'

  it('splits around the cited range', () => {
    expect(splitHighlight(text, 11, 23)).toEqual({ before: 'Slide one. ', match: 'ARR of $2.1M', after: ' and growing.' })
  })

  it('handles a range at the very start and the very end', () => {
    expect(splitHighlight(text, 0, 5)).toEqual({ before: '', match: 'Slide', after: text.slice(5) })
    expect(splitHighlight(text, 24, text.length).match).toBe('and growing.')
  })

  it('clamps offsets outside the text', () => {
    expect(splitHighlight(text, -5, 5).match).toBe('Slide')
    expect(splitHighlight(text, 30, 999)).toEqual({ before: text.slice(0, 30), match: text.slice(30), after: '' })
  })

  it('yields no match for a missing, reversed or invalid range', () => {
    expect(splitHighlight(text, null, null)).toEqual({ before: text, match: '', after: '' })
    expect(splitHighlight(text, 10, 3).match).toBe('')
    expect(splitHighlight(text, Number.NaN, 4).match).toBe('')
  })
})

describe('pageAt', () => {
  it('finds the page that contains an offset', () => {
    expect(pageAt([0, 100, 250], 0)).toBe(1)
    expect(pageAt([0, 100, 250], 99)).toBe(1)
    expect(pageAt([0, 100, 250], 100)).toBe(2)
    expect(pageAt([0, 100, 250], 9999)).toBe(3)
  })

  it('counts text before the first page start as page 1', () => {
    expect(pageAt([20, 100], 5)).toBe(1)
  })

  it('is null for a source without pages or without an offset', () => {
    expect(pageAt([], 10)).toBeNull()
    expect(pageAt([0, 100], null)).toBeNull()
  })
})
