import { screen, waitFor, within } from '@testing-library/react'

import type { DealPage } from '@/api/types'
import { dealListItem, IDS, me } from '@/test/fixtures'
import { apiError, mockApi, pending, type MockRequest } from '@/test/mockApi'
import { renderRoute } from '@/test/render'

import { hasActiveRun } from './usePipeline'

function page(items = [dealListItem()], next: string | null = null): DealPage {
  return { items, next_cursor: next }
}

const lastQuery = (api: ReturnType<typeof mockApi>) => api.callsTo('GET /deals').at(-1)?.query

describe('PipelinePage', () => {
  it('lists deals with their fit, stage, runs, flags and date', async () => {
    mockApi({
      'GET /me': me(),
      'GET /deals': page([
        dealListItem({ flags: ['hidden_text', 'domain_unresolved', 'other_flag'], deep_status: 'running' }),
        dealListItem({ id: IDS.deal2, name: 'Beta Labs', domain: 'beta.example', fit_label: null, triage_status: null, deep_status: null }),
      ]),
    })
    renderRoute('/')
    const table = await screen.findByRole('table', { name: 'Deals' })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(3)
    const acme = rows[1]!
    expect(within(acme).getByRole('link', { name: 'Acme Robotics' })).toHaveAttribute('href', `/deals/${IDS.deal}`)
    expect(within(acme).getByText('acme.example')).toBeInTheDocument()
    expect(within(acme).getByText('Prioritize')).toBeInTheDocument()
    expect(within(acme).getByText('Screening')).toBeInTheDocument()
    expect(within(acme).getByText('Succeeded')).toBeInTheDocument()
    expect(within(acme).getByText('Running')).toBeInTheDocument()
    expect(within(acme).getByText('Hidden text in deck')).toBeInTheDocument()
    expect(within(acme).getByText('Domain not resolved')).toBeInTheDocument()
    expect(within(acme).getByText('Other flag')).toBeInTheDocument()
    expect(within(rows[2]!).getByText('Untriaged')).toBeInTheDocument()
    expect(within(rows[2]!).getByText('None yet')).toBeInTheDocument()
  })

  it('filters by fit label with chips', async () => {
    const api = mockApi({ 'GET /me': me(), 'GET /deals': page() })
    const { user, router } = renderRoute('/')
    await screen.findByRole('table', { name: 'Deals' })
    const chips = screen.getByRole('group', { name: 'Fit' })
    expect(within(chips).getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(within(chips).getByRole('button', { name: 'Consider' }))
    await waitFor(() => expect(lastQuery(api)?.get('fit')).toBe('consider'))
    expect(within(chips).getByRole('button', { name: 'Consider' })).toHaveAttribute('aria-pressed', 'true')
    expect(router.state.location.search).toBe('?fit=consider')

    await user.click(within(chips).getByRole('button', { name: 'Untriaged' }))
    await waitFor(() => expect(lastQuery(api)?.get('fit')).toBe('untriaged'))

    await user.click(within(chips).getByRole('button', { name: 'All' }))
    await waitFor(() => expect(lastQuery(api)?.has('fit')).toBe(false))
  })

  it('filters by stage and searches', async () => {
    const api = mockApi({ 'GET /me': me(), 'GET /deals': page() })
    const { user } = renderRoute('/')
    await screen.findByRole('table', { name: 'Deals' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Stage' }), 'diligence')
    await waitFor(() => expect(lastQuery(api)?.get('stage')).toBe('diligence'))

    await user.type(screen.getByRole('textbox', { name: 'Search by company or domain' }), '  acme ')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(lastQuery(api)?.get('q')).toBe('acme'))
    expect(lastQuery(api)?.get('stage')).toBe('diligence')
    expect(lastQuery(api)?.get('limit')).toBe('50')
  })

  it('reads filters from the URL and ignores unknown values', async () => {
    const api = mockApi({ 'GET /me': me(), 'GET /deals': page() })
    renderRoute('/?fit=pass&stage=bogus&q=beta')
    await screen.findByRole('table', { name: 'Deals' })
    const query = lastQuery(api)
    expect(query?.get('fit')).toBe('pass')
    expect(query?.has('stage')).toBe(false)
    expect(query?.get('q')).toBe('beta')
    expect(screen.getByRole('textbox', { name: 'Search by company or domain' })).toHaveValue('beta')
  })

  it('loads more with the next cursor', async () => {
    const api = mockApi({
      'GET /me': me(),
      'GET /deals': (request: MockRequest) =>
        request.query.get('cursor') === 'c2' ? page([dealListItem({ id: IDS.deal2, name: 'Beta Labs' })]) : page([dealListItem()], 'c2'),
    })
    const { user } = renderRoute('/')
    await user.click(await screen.findByRole('button', { name: 'Load more' }))
    expect(await screen.findByRole('link', { name: 'Beta Labs' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Acme Robotics' })).toBeInTheDocument()
    expect(api.callsTo('GET /deals').at(-1)?.query.get('cursor')).toBe('c2')
    expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull()
  })

  it('shows empty states for no deals and for no matches', async () => {
    mockApi({ 'GET /me': me(), 'GET /deals': page([]) })
    const first = renderRoute('/')
    expect(await screen.findByText('No deals yet')).toBeInTheDocument()
    first.unmount()
    mockApi({ 'GET /me': me(), 'GET /deals': page([]) })
    renderRoute('/?fit=pass')
    expect(await screen.findByText('No deals match these filters')).toBeInTheDocument()
  })

  it('shows loading and error states', async () => {
    mockApi({ 'GET /me': me(), 'GET /deals': pending() })
    const first = renderRoute('/')
    expect(await screen.findByText('Loading deals…')).toBeInTheDocument()
    first.unmount()
    mockApi({ 'GET /me': me(), 'GET /deals': apiError(500, 'The database is down.') })
    renderRoute('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('The database is down.')
  })
})

describe('hasActiveRun', () => {
  it('is true while any deal has a queued, running or budget-waiting run', () => {
    expect(hasActiveRun(undefined)).toBe(false)
    expect(hasActiveRun([page([dealListItem()])])).toBe(false)
    expect(hasActiveRun([page([dealListItem({ triage_status: 'queued' })])])).toBe(true)
    expect(hasActiveRun([page(), page([dealListItem({ deep_status: 'running' })])])).toBe(true)
    expect(hasActiveRun([page([dealListItem({ deep_status: 'waiting_budget' })])])).toBe(true)
  })
})

describe('pipeline polling', () => {
  it('refetches every 10 seconds while a run is active, and stops after', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let calls = 0
    mockApi({
      'GET /me': me(),
      'GET /deals': () => {
        calls += 1
        return page([dealListItem({ triage_status: calls < 2 ? 'running' : 'succeeded' })])
      },
    })
    renderRoute('/')
    await screen.findByRole('table', { name: 'Deals' })
    expect(calls).toBe(1)
    await vi.advanceTimersByTimeAsync(10_000)
    await waitFor(() => expect(calls).toBe(2))
    await vi.advanceTimersByTimeAsync(30_000)
    expect(calls).toBe(2)
  })
})
