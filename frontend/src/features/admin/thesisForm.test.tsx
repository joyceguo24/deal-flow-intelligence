import { screen, within } from '@testing-library/react'

import { me, thesis } from '@/test/fixtures'
import { apiError, mockApi, pending, reply, sequence } from '@/test/mockApi'
import { renderRoute } from '@/test/render'

import { initialThesisForm, thesisSchema } from './thesisSchema'

const PATH = '/admin?tab=thesis'

async function openThesis(extra = {}) {
  const api = mockApi({ 'GET /me': me('admin'), 'GET /admin/thesis': [thesis(), thesis({ version: 2, status: 'retired', criteria: { summary: 'Older thesis.' } })], ...extra })
  const view = renderRoute(PATH)
  const form = await screen.findByRole('form', { name: 'Investment thesis' })
  return { ...view, api, form }
}

describe('ThesisForm', () => {
  it('starts from the latest version', async () => {
    const { form } = await openThesis()
    expect(within(form).getByLabelText('Summary')).toHaveValue('Seed and Series A business software.')
    expect(within(form).getByLabelText('Seed')).toBeChecked()
    expect(within(form).getByLabelText('Series A')).toBeChecked()
    expect(within(form).getByLabelText('Growth')).not.toBeChecked()
    expect(within(form).getByLabelText('Sectors')).toHaveValue('B2B software\nDeveloper tools')
    expect(within(form).getByLabelText('Check size minimum (USD)')).toHaveValue('500000')
    expect(screen.getByText(/Publishing creates version 4/)).toBeInTheDocument()
  })

  it('validates every field before publishing', async () => {
    const { user, form, api } = await openThesis()
    await user.clear(within(form).getByLabelText('Summary'))
    await user.type(within(form).getByLabelText('Summary'), 'Too short')
    await user.click(within(form).getByLabelText('Seed'))
    await user.click(within(form).getByLabelText('Series A'))
    await user.clear(within(form).getByLabelText('Sectors'))
    await user.type(within(form).getByLabelText('Sectors'), '   ')
    await user.clear(within(form).getByLabelText('Check size minimum (USD)'))
    await user.type(within(form).getByLabelText('Check size minimum (USD)'), '5000000')
    await user.click(within(form).getByRole('button', { name: 'Publish new version' }))

    expect(within(form).getByText('Write at least 10 characters.')).toBeInTheDocument()
    expect(within(form).getByText('Choose at least one stage.')).toBeInTheDocument()
    expect(within(form).getByText('Add at least 1 sector, one per line.')).toBeInTheDocument()
    expect(within(form).getByText('The maximum must be at least the minimum.')).toBeInTheDocument()
    expect(api.callsTo('POST /admin/thesis')).toHaveLength(0)
  })

  it('publishes the criteria, one item per line, as a new version', async () => {
    const { user, form, api } = await openThesis({
      'GET /admin/thesis': sequence([thesis()], [thesis({ version: 4 }), thesis()]),
      'POST /admin/thesis': reply(201, thesis({ version: 4 })),
    })
    await user.click(within(form).getByLabelText('Growth'))
    await user.type(within(form).getByLabelText('Geographies'), '\n\n  North America  ')
    await user.type(within(form).getByLabelText('Deal-breakers'), 'Crypto token sales')
    await user.click(within(form).getByRole('button', { name: 'Publish new version' }))

    expect(await screen.findByText('Version 4 published.')).toBeInTheDocument()
    expect(api.callsTo('POST /admin/thesis')[0]?.json).toEqual({
      criteria: {
        summary: 'Seed and Series A business software.',
        stages: ['seed', 'series_a', 'growth'],
        sectors: ['B2B software', 'Developer tools'],
        geographies: ['Europe', 'North America'],
        must_haves: ['Technical founder'],
        deal_breakers: ['Crypto token sales'],
        check_size: { min_usd: 500000, max_usd: 4000000 },
      },
    })
  })

  it('shows the server message when publishing fails', async () => {
    const { user, form } = await openThesis({ 'POST /admin/thesis': apiError(422, 'The request is not valid.', 'invalid', { fields: [{ field: 'criteria.sectors', message: 'items must not be empty' }] }) })
    await user.click(within(form).getByRole('button', { name: 'Publish new version' }))
    expect(await within(form).findByText('The request is not valid. criteria.sectors: items must not be empty')).toBeInTheDocument()
  })

  it('shows the version history read-only', async () => {
    await openThesis()
    const history = screen.getByRole('list', { name: 'Thesis versions' })
    expect(within(history).getByText('Version 3')).toBeInTheDocument()
    expect(within(history).getByText('Retired')).toBeInTheDocument()
    expect(within(history).getByText('Older thesis.')).toBeInTheDocument()
    expect(within(history).queryByRole('textbox')).toBeNull()
  })

  it('starts empty when nothing was published, and shows loading and error states', async () => {
    mockApi({ 'GET /me': me('admin'), 'GET /admin/thesis': [] })
    const first = renderRoute(PATH)
    expect(await screen.findByLabelText('Summary')).toHaveValue('')
    expect(screen.getByText('No versions published yet.')).toBeInTheDocument()
    first.unmount()

    mockApi({ 'GET /me': me('admin'), 'GET /admin/thesis': pending() })
    const second = renderRoute(PATH)
    expect(await screen.findByText('Loading the thesis…')).toBeInTheDocument()
    second.unmount()

    mockApi({ 'GET /me': me('admin'), 'GET /admin/thesis': apiError(500, 'Down.') })
    renderRoute(PATH)
    expect(await screen.findByRole('alert')).toHaveTextContent('Down.')
  })
})

describe('thesisSchema', () => {
  it('limits the number of lines and their length', () => {
    const base = { ...initialThesisForm(thesis().criteria) }
    expect(thesisSchema.safeParse({ ...base, mustHaves: Array.from({ length: 21 }, (_, i) => `item ${i}`).join('\n') }).success).toBe(false)
    expect(thesisSchema.safeParse({ ...base, sectors: 'x'.repeat(201) }).success).toBe(false)
    expect(thesisSchema.safeParse({ ...base, checkMin: '1.5' }).success).toBe(false)
    expect(thesisSchema.safeParse(base).success).toBe(true)
  })

  it('reads loosely typed criteria defensively', () => {
    expect(initialThesisForm({ stages: 'seed', sectors: [1, 'SaaS'], check_size: null })).toMatchObject({ stages: [], sectors: 'SaaS', checkMin: '' })
  })
})
