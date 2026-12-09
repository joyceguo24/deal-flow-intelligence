import { fireEvent, screen, waitFor, within } from '@testing-library/react'

import { deal, IDS, me } from '@/test/fixtures'
import { apiError, mockApi, reply } from '@/test/mockApi'
import { renderRoute } from '@/test/render'

import { submitDealSchema } from './submitDealSchema'

const pdf = () => new File(['%PDF-1.7'], 'acme-deck.pdf', { type: 'application/pdf' })

function routes(extra = {}) {
  return { 'GET /me': me(), 'GET /deals': { items: [], next_cursor: null }, ...extra }
}

async function openDialog() {
  const view = renderRoute('/')
  await view.user.click(await screen.findByRole('button', { name: 'Submit deal' }))
  return { ...view, dialog: await screen.findByRole('dialog', { name: 'Submit a deal' }) }
}

describe('submitDealSchema', () => {
  const valid = { companyDomain: 'acme.example', companyName: '', kind: 'deck', files: [pdf()] }

  it('accepts a domain, typed as a URL or not, and drops an empty name', () => {
    expect(submitDealSchema.parse(valid).companyName).toBeUndefined()
    expect(submitDealSchema.safeParse({ ...valid, companyDomain: 'https://www.acme.example/about' }).success).toBe(true)
  })

  it.each(['', 'acme', 'not a domain.com', 'acme.', 'a'.repeat(301) + '.com'])('rejects the domain %j', (companyDomain) => {
    expect(submitDealSchema.safeParse({ ...valid, companyDomain }).success).toBe(false)
  })

  it('accepts pdf, pptx, docx, txt and md, and nothing else', () => {
    for (const name of ['a.PDF', 'b.pptx', 'c.docx', 'd.txt', 'e.md']) {
      expect(submitDealSchema.safeParse({ ...valid, files: [new File(['x'], name)] }).success).toBe(true)
    }
    expect(submitDealSchema.safeParse({ ...valid, files: [new File(['x'], 'run.exe')] }).success).toBe(false)
    expect(submitDealSchema.safeParse({ ...valid, files: [] }).success).toBe(false)
    expect(submitDealSchema.safeParse({ ...valid, kind: 'memo' }).success).toBe(false)
  })
})

describe('SubmitDealDialog', () => {
  it('validates before sending anything', async () => {
    const api = mockApi(routes())
    const { user, dialog } = await openDialog()
    await user.click(within(dialog).getByRole('button', { name: 'Submit deal' }))
    expect(within(dialog).getByText('Enter the company domain.')).toBeInTheDocument()
    expect(within(dialog).getByText('Choose at least one file.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Company domain')).toHaveAttribute('aria-invalid', 'true')

    await user.type(within(dialog).getByLabelText('Company domain'), 'not a domain')
    // The picker filters by type; a file dropped past it must still be refused.
    fireEvent.change(within(dialog).getByLabelText('Files'), { target: { files: [new File(['x'], 'notes.xlsx')] } })
    await user.click(within(dialog).getByRole('button', { name: 'Submit deal' }))
    expect(within(dialog).getByText('Enter a domain such as example.com.')).toBeInTheDocument()
    expect(within(dialog).getByText(/Only these file types are accepted/)).toBeInTheDocument()
    expect(api.callsTo('POST /deals')).toHaveLength(0)
  })

  it('submits multipart with an idempotency key and opens the deal', async () => {
    vi.spyOn(crypto, 'randomUUID').mockReturnValue('11111111-1111-4111-8111-111111111111')
    const api = mockApi(routes({
      'POST /deals': reply(202, { deal_id: IDS.deal, run_id: IDS.run, deal_created: true, documents_added: 2, duplicates: 0 }),
      [`GET /deals/${IDS.deal}`]: deal(),
    }))
    const { user, dialog, router } = await openDialog()
    await user.type(within(dialog).getByLabelText('Company domain'), ' acme.example ')
    await user.type(within(dialog).getByLabelText('Company name (optional)'), 'Acme Robotics')
    await user.selectOptions(within(dialog).getByLabelText('Document kind'), 'data_room')
    await user.upload(within(dialog).getByLabelText('Files'), [pdf(), new File(['# notes'], 'notes.md')])
    const chosen = within(dialog).getByRole('list', { name: 'Chosen files' })
    expect(within(chosen).getAllByRole('listitem')).toHaveLength(2)
    await user.click(within(dialog).getByRole('button', { name: 'Remove notes.md' }))
    expect(within(chosen).getAllByRole('listitem')).toHaveLength(1)
    await user.click(within(dialog).getByRole('button', { name: 'Submit deal' }))

    await waitFor(() => expect(router.state.location.pathname).toBe(`/deals/${IDS.deal}`))
    const call = api.callsTo('POST /deals')[0]
    expect(call?.headers['Idempotency-Key']).toBe('11111111-1111-4111-8111-111111111111')
    expect(call?.headers['X-Requested-With']).toBe('vci')
    expect(call?.form?.get('company_domain')).toBe('acme.example')
    expect(call?.form?.get('company_name')).toBe('Acme Robotics')
    expect(call?.form?.get('kind')).toBe('data_room')
    expect(call?.form?.getAll('files').map((file) => (file as File).name)).toEqual(['acme-deck.pdf'])
  })

  it('uses a new idempotency key each time the dialog opens, and the same key on a retry', async () => {
    const keys = ['aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'] as const
    const uuid = vi.spyOn(crypto, 'randomUUID').mockReturnValueOnce(keys[0]).mockReturnValueOnce(keys[1])
    const api = mockApi(routes({ 'POST /deals': apiError(422, 'The domain could not be read.') }))
    const { user, dialog } = await openDialog()
    await user.type(within(dialog).getByLabelText('Company domain'), 'acme.example')
    await user.upload(within(dialog).getByLabelText('Files'), pdf())
    await user.click(within(dialog).getByRole('button', { name: 'Submit deal' }))
    expect(await within(dialog).findByText('The domain could not be read.')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Submit deal' }))
    await waitFor(() => expect(api.callsTo('POST /deals')).toHaveLength(2))
    expect(api.callsTo('POST /deals').map((call) => call.headers['Idempotency-Key'])).toEqual([keys[0], keys[0]])

    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await user.click(screen.getByRole('button', { name: 'Submit deal' }))
    const reopened = await screen.findByRole('dialog', { name: 'Submit a deal' })
    expect(within(reopened).getByLabelText('Company domain')).toHaveValue('')
    expect(uuid).toHaveBeenCalledTimes(2)
  })
})
