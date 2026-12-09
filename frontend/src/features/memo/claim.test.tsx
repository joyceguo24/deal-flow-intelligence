import { screen, within } from '@testing-library/react'

import { citation, claim, IDS, source } from '@/test/fixtures'
import { apiError, mockApi, reply } from '@/test/mockApi'
import { renderWithViewer } from '@/test/renderWithViewer'

import { ClaimCard, ClaimList } from './ClaimCard'
import { ClaimStatusBadge } from './ClaimStatusBadge'

describe('ClaimStatusBadge', () => {
  it.each([
    ['corroborated', 'Corroborated', 'Two or more independent sources agree'],
    ['single_source', 'Single source', 'One independent source'],
    ['founder_reported', 'Founder reported', "Only the company's own materials"],
    ['conflicting', 'Conflicting', 'Sources disagree'],
    ['unverified', 'Unverified', 'Nothing found'],
  ])('labels %s and explains it in plain language', (status, label, description) => {
    renderWithViewer(<ClaimStatusBadge status={status} />)
    const badge = screen.getByText(label)
    expect(badge.closest('[data-status]')).toHaveAttribute('data-status', status)
    expect(screen.getByRole('tooltip', { hidden: true })).toHaveTextContent(description)
    const trigger = badge.closest('[tabindex="0"]')
    expect(trigger).toHaveAccessibleDescription(description)
  })

  it('makes conflicting stand out in amber', () => {
    renderWithViewer(<ClaimStatusBadge status="conflicting" />)
    expect(screen.getByText('Conflicting').closest('[data-status]')).toHaveClass('bg-amber-100', 'font-semibold')
  })

  it('shows an unknown status as text', () => {
    renderWithViewer(<ClaimStatusBadge status="partly_checked" />)
    expect(screen.getByText('Partly checked')).toBeInTheDocument()
  })
})

describe('ClaimCard', () => {
  it('shows the claim, its status and a reviewed mark', () => {
    renderWithViewer(<ClaimCard claim={claim({ status: 'corroborated', reviewer_verdict: 'supported', high_stakes: true })} />)
    const card = screen.getByRole('article', { name: 'Acme has $2.1M in annual recurring revenue.' })
    expect(within(card).getByText('Corroborated')).toBeInTheDocument()
    expect(within(card).getByText('✓ Reviewed')).toBeInTheDocument()
    expect(within(card).getByText('High stakes')).toBeInTheDocument()
    expect(within(card).getByText('$2,100,000 ARR')).toBeInTheDocument()
  })

  it('has no reviewed mark unless the reviewer found the claim supported', () => {
    renderWithViewer(<ClaimCard claim={claim({ reviewer_verdict: null })} />)
    expect(screen.queryByText('✓ Reviewed')).toBeNull()
  })

  it('marks a kept conflict the reviewer doubted', () => {
    renderWithViewer(<ClaimCard claim={claim({ status: 'conflicting', reviewer_verdict: 'unsupported' })} />)
    expect(screen.getByText('Reviewer doubts')).toBeInTheDocument()
    expect(screen.queryByText('✓ Reviewed')).toBeNull()
  })

  it('outlines a conflicting claim and marks a contradicting citation as "Disagrees"', async () => {
    const conflicting = claim({
      status: 'conflicting',
      citations: [citation(), citation({ source_id: IDS.source2, source_title: 'Trade press', stance: 'contradicts', quote: 'about $1M', founder_material: false, source_kind: 'web' })],
    })
    const { user } = renderWithViewer(<ClaimCard claim={conflicting} />)
    expect(screen.getByRole('article')).toHaveClass('border-amber-400')
    const toggle = screen.getByRole('button', { name: 'Show 2 citations (1 disagrees)' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')

    const items = within(screen.getByRole('list', { name: 'Citations' })).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveAttribute('data-stance', 'supports')
    expect(within(items[0]!).getByText('Supports')).toBeInTheDocument()
    expect(within(items[0]!).getByText('Founder material')).toBeInTheDocument()
    expect(within(items[0]!).getByText(/Deck · Page 4 · Retrieved/)).toBeInTheDocument()
    expect(items[1]).toHaveAttribute('data-stance', 'contradicts')
    expect(within(items[1]!).getByText('Disagrees')).toBeInTheDocument()
    expect(within(items[1]!).getByText('about $1M')).toBeInTheDocument()
    expect(within(items[1]!).getByRole('button')).toHaveClass('border-red-600')
  })

  it('opens the source viewer at the cited range when a citation is clicked', async () => {
    mockApi({ [`GET /sources/${IDS.source}`]: source() })
    const { user } = renderWithViewer(<ClaimCard claim={claim()} />)
    await user.click(screen.getByRole('button', { name: 'Show 1 citation' }))
    await user.click(screen.getByRole('button', { name: /ARR of \$2\.1M/ }))
    const viewer = await screen.findByRole('dialog', { name: 'Source' })
    expect(await within(viewer).findByLabelText('Cited passage')).toHaveTextContent('ARR of $2.1M')
  })

  it('says when a claim has no citations', () => {
    renderWithViewer(<ClaimCard claim={claim({ citations: [], status: 'unverified' })} />)
    expect(screen.getByText('No citations')).toBeInTheDocument()
  })

  it('sends feedback and reflects my verdict', async () => {
    const api = mockApi({ [`PUT /claims/${IDS.claim}/feedback`]: reply(204) })
    const { user } = renderWithViewer(<ClaimCard claim={claim({ my_feedback: 'correct' })} />)
    const group = screen.getByRole('group', { name: 'Your feedback on this claim' })
    expect(within(group).getByRole('button', { name: 'Correct' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(group).getByRole('button', { name: 'Incorrect' })).toHaveAttribute('aria-pressed', 'false')

    await user.click(within(group).getByRole('button', { name: 'Add a note' }))
    await user.type(screen.getByLabelText('Note for your feedback (optional)'), 'Slide 12 says $1.8M.')
    await user.click(within(group).getByRole('button', { name: 'Missing context' }))
    expect(api.callsTo(`PUT /claims/${IDS.claim}/feedback`)[0]?.json).toEqual({ verdict: 'missing_context', note: 'Slide 12 says $1.8M.' })
    expect(api.calls[0]?.headers['X-Requested-With']).toBe('vci')
  })

  it('sends a verdict without a note, and shows a failure', async () => {
    const api = mockApi({ [`PUT /claims/${IDS.claim}/feedback`]: apiError(404, 'Claim not found.') })
    const { user } = renderWithViewer(<ClaimCard claim={claim()} />)
    await user.click(screen.getByRole('button', { name: 'Unsupported' }))
    expect(await screen.findByText('Claim not found.')).toBeInTheDocument()
    expect(api.calls[0]?.json).toEqual({ verdict: 'unsupported', note: null })
  })
})

describe('ClaimList', () => {
  it('shows the empty text when there are no claims', () => {
    renderWithViewer(<ClaimList claims={[]} emptyText="Nothing verified." />)
    expect(screen.getByText('Nothing verified.')).toBeInTheDocument()
  })
})
