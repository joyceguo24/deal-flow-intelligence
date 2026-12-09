import { screen, waitFor, within } from '@testing-library/react'

import { deal, deepMemo, IDS, me, run, source, triageMemo } from '@/test/fixtures'
import { apiError, mockApi, pending, reply, sequence, type Routes } from '@/test/mockApi'
import { renderRoute } from '@/test/render'

const DEAL = `GET /deals/${IDS.deal}`
const MEMO = `GET /deals/${IDS.deal}/memo`
const PATH = `/deals/${IDS.deal}`

function memoRoute(triage: unknown = triageMemo(), deep: unknown = apiError(404, 'Memo not found.', 'not_found')) {
  return (request: { query: URLSearchParams }) => (request.query.get('kind') === 'deep' ? deep : triage)
}

function routes(extra: Routes = {}): Routes {
  return { 'GET /me': me(), [DEAL]: deal(), [MEMO]: memoRoute(), ...extra }
}

describe('DealPage header and runs', () => {
  it('shows the deal with its fit, flags and runs', async () => {
    mockApi(routes({
      [DEAL]: deal({
        flags: ['hidden_text'],
        runs: [
          run({ id: 'r3', tier: 'deep', status: 'queued', eta_minutes: 4, finished_at: null }),
          run({ id: 'r2', tier: 'deep', status: 'failed', error: 'Budget exceeded.' }),
          run(),
        ],
      }),
      [`POST /runs/r3/cancel`]: reply(200, {}),
    }))
    renderRoute(PATH)
    expect(await screen.findByRole('heading', { name: 'Acme Robotics' })).toBeInTheDocument()
    expect(screen.getByText('acme.example')).toBeInTheDocument()
    expect(screen.getByText('Hidden text in deck')).toBeInTheDocument()
    const runs = screen.getByRole('list', { name: 'Runs' })
    expect(within(runs).getByText('Queued, about 4 min')).toBeInTheDocument()
    expect(within(runs).getByText('Budget exceeded.')).toBeInTheDocument()
    expect(within(runs).getAllByRole('button', { name: 'Cancel' })).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Deep research running…' })).toBeDisabled()
  })

  it('describes running and budget-waiting runs', async () => {
    mockApi(routes({ [DEAL]: deal({ runs: [run({ status: 'running', step: 'web_research' }), run({ id: 'r9', status: 'waiting_budget', eta_minutes: null })] }) }))
    renderRoute(PATH)
    expect(await screen.findByText('Running: Web research')).toBeInTheDocument()
    expect(screen.getByText('Waiting for budget')).toBeInTheDocument()
  })

  it('changes the stage', async () => {
    const api = mockApi(routes({ [`PATCH /deals/${IDS.deal}`]: reply(200, deal({ stage: 'diligence' })) }))
    const { user } = renderRoute(PATH)
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Stage' }), 'diligence')
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Stage' })).toHaveValue('diligence'))
    expect(api.callsTo(`PATCH /deals/${IDS.deal}`)[0]?.json).toEqual({ stage: 'diligence' })
    expect(api.callsTo(`PATCH /deals/${IDS.deal}`)[0]?.headers['X-Requested-With']).toBe('vci')
  })

  it('starts deep research and cancels a run', async () => {
    const api = mockApi(routes({
      [DEAL]: sequence(deal(), deal({ runs: [run({ id: 'r5', tier: 'deep', status: 'queued', eta_minutes: 12 }), run()] })),
      [`POST /deals/${IDS.deal}/runs`]: reply(202, { run_id: 'r5', created: true }),
      'POST /runs/r5/cancel': reply(200, {}),
    }))
    const { user } = renderRoute(PATH)
    await user.click(await screen.findByRole('button', { name: 'Run deep research' }))
    expect(await screen.findByText('Queued, about 12 min')).toBeInTheDocument()
    expect(api.callsTo(`POST /deals/${IDS.deal}/runs`)[0]?.json).toEqual({ tier: 'deep' })
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(api.callsTo('POST /runs/r5/cancel')).toHaveLength(1))
  })

  it('polls every 5 seconds while a run is active, then reloads the memo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const api = mockApi(routes({
      [DEAL]: sequence(deal({ runs: [run({ status: 'running' })] }), deal()),
    }))
    renderRoute(PATH)
    await screen.findByRole('heading', { name: 'Acme Robotics' })
    await waitFor(() => expect(api.callsTo(MEMO)).toHaveLength(1))
    await vi.advanceTimersByTimeAsync(5_000)
    await waitFor(() => expect(api.callsTo(DEAL)).toHaveLength(2))
    await waitFor(() => expect(api.callsTo(MEMO)).toHaveLength(2))
    await vi.advanceTimersByTimeAsync(20_000)
    expect(api.callsTo(DEAL)).toHaveLength(2)
  })

  it('adds documents', async () => {
    const api = mockApi(routes({ [`POST /deals/${IDS.deal}/documents`]: reply(202, { deal_id: IDS.deal, run_id: IDS.run, deal_created: false, documents_added: 1, duplicates: 1 }) }))
    const { user } = renderRoute(PATH)
    await user.click(await screen.findByRole('button', { name: 'Add documents' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add documents' })
    await user.click(within(dialog).getByRole('button', { name: 'Upload' }))
    expect(within(dialog).getByText('Choose at least one file.')).toBeInTheDocument()
    await user.selectOptions(within(dialog).getByLabelText('Document kind'), 'call_notes')
    await user.upload(within(dialog).getByLabelText('Files'), new File(['notes'], 'call.txt'))
    await user.click(within(dialog).getByRole('button', { name: 'Upload' }))
    expect(await within(dialog).findByText('1 document added, 1 already on the deal. Triage will run again with the new material.')).toBeInTheDocument()
    const call = api.callsTo(`POST /deals/${IDS.deal}/documents`)[0]
    expect(call?.form?.get('kind')).toBe('call_notes')
    expect((call?.form?.get('files') as File).name).toBe('call.txt')
    await user.click(within(dialog).getByRole('button', { name: 'Done' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('shows not found, loading and error states', async () => {
    mockApi({ 'GET /me': me(), [DEAL]: apiError(404, 'Deal not found.', 'not_found') })
    const first = renderRoute(PATH)
    expect(await screen.findByText('That deal does not exist.')).toBeInTheDocument()
    first.unmount()
    mockApi({ 'GET /me': me(), [DEAL]: pending() })
    const second = renderRoute(PATH)
    expect(await screen.findByText('Loading the deal…')).toBeInTheDocument()
    second.unmount()
    mockApi({ 'GET /me': me(), [DEAL]: apiError(500, 'Server down.') })
    renderRoute(PATH)
    expect(await screen.findByRole('alert')).toHaveTextContent('Server down.')
  })
})

describe('Triage tab', () => {
  it('shows the snapshot, red flags, fit reasons and key facts', async () => {
    mockApi(routes({ [`GET /sources/${IDS.source}`]: source() }))
    const { user } = renderRoute(PATH)
    const snapshot = await screen.findByRole('region', { name: 'Company snapshot' })
    expect(within(snapshot).getByText('Robotics')).toBeInTheDocument()
    expect(within(snapshot).getByText('$3,000,000')).toBeInTheDocument()
    expect(within(snapshot).getByRole('link', { name: 'https://acme.example' })).toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'Red flags' })).getByText(/differs between slides/)).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Key facts' })).toHaveTextContent('Acme has $2.1M in annual recurring revenue.')
    expect(screen.getByText(/thesis version 3/)).toBeInTheDocument()
    const reasons = screen.getByRole('list', { name: 'Fit reasons' })
    expect(within(reasons).getByText('Meets')).toBeInTheDocument()
    await user.click(within(reasons).getByRole('button', { name: 'Show 1 citation' }))
    await user.click(within(reasons).getByRole('button', { name: /Seed round/ }))
    expect(await screen.findByRole('dialog', { name: 'Source' })).toBeInTheDocument()
    expect(await screen.findByLabelText('Cited passage')).toHaveTextContent('Seed round')
    expect(within(screen.getByRole('dialog', { name: 'Source' })).getByText('Page 2')).toBeInTheDocument()
  })

  it('handles a sparse snapshot', async () => {
    mockApi(routes({ [MEMO]: memoRoute(triageMemo({ sections: [{ key: 'snapshot' }], fit_reasons: [], claims: [], dropped_claims: 3 })) }))
    renderRoute(PATH)
    expect(await screen.findByText('Unnamed company')).toBeInTheDocument()
    expect(screen.getByText('None noted.')).toBeInTheDocument()
    expect(screen.getByText('No fit reasons were given.')).toBeInTheDocument()
    expect(screen.getByText('No key facts could be verified.')).toBeInTheDocument()
    expect(screen.getByText(/3 facts were left out/)).toBeInTheDocument()
  })

  it('says when triage has not finished', async () => {
    mockApi(routes({ [MEMO]: memoRoute(apiError(404, 'Memo not found.')) }))
    renderRoute(PATH)
    expect(await screen.findByText('No triage yet')).toBeInTheDocument()
  })
})

describe('Memo tab', () => {
  it('offers deep research when no memo exists', async () => {
    const api = mockApi(routes({ [`POST /deals/${IDS.deal}/runs`]: reply(202, { run_id: 'r5', created: true }) }))
    const { user } = renderRoute(`${PATH}?tab=memo`)
    const empty = await screen.findByText('No investment memo yet')
    await user.click(within(empty.parentElement!).getByRole('button', { name: 'Run deep research' }))
    await waitFor(() => expect(api.callsTo(`POST /deals/${IDS.deal}/runs`)).toHaveLength(1))
  })

  it('shows sections in order with their claims, founder questions and dropped claims', async () => {
    mockApi(routes({ [MEMO]: memoRoute(triageMemo(), deepMemo()) }))
    renderRoute(`${PATH}?tab=memo`)
    const overview = await screen.findByRole('region', { name: 'Company overview' })
    const headings = screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)
    expect(headings).toEqual(['Runs', 'Company overview', 'Traction and financials', 'Questions for the founders'])
    expect(within(overview).getByText('Acme was founded in 2021.')).toBeInTheDocument()
    expect(within(overview).getByText('✓ Reviewed')).toBeInTheDocument()
    const traction = screen.getByRole('region', { name: 'Traction and financials' })
    expect(within(traction).getByText('Conflicting')).toBeInTheDocument()
    expect(within(traction).getByRole('button', { name: 'Show 2 citations (1 disagrees)' })).toBeInTheDocument()
    expect(screen.getByText('2 claims were left out because they could not be verified.')).toBeInTheDocument()
    expect(screen.getByText(/thesis version 3 · template version 2/)).toBeInTheDocument()
    expect(screen.getByText('Strong team; revenue needs checking.')).toBeInTheDocument()
    const questions = screen.getByRole('list', { name: 'Founder questions' })
    expect(within(questions).getAllByRole('listitem')).toHaveLength(2)
    expect(within(questions).getByText('Sources disagree')).toBeInTheDocument()
  })

  it('uses the singular for one dropped claim, and shows a load error', async () => {
    mockApi(routes({ [MEMO]: memoRoute(triageMemo(), deepMemo({ dropped_claims: 1, founder_questions: [], claims: [] })) }))
    const first = renderRoute(`${PATH}?tab=memo`)
    expect(await screen.findByText('1 claim was left out because they could not be verified.')).toBeInTheDocument()
    expect(screen.getByText('No questions.')).toBeInTheDocument()
    first.unmount()
    mockApi(routes({ [MEMO]: memoRoute(triageMemo(), apiError(500, 'Memo store down.')) }))
    renderRoute(`${PATH}?tab=memo`)
    expect(await screen.findByText('Memo store down.')).toBeInTheDocument()
  })
})

describe('Documents tab', () => {
  it('lists documents with status, pages, hidden text and a download link', async () => {
    mockApi(routes({
      [DEAL]: deal({
        documents: [
          { ...deal().documents[0]!, hidden_text_chars: 1200 },
          { ...deal().documents[0]!, id: 'o2', filename: 'broken.pptx', status: 'failed', error: 'The file could not be read.', page_count: null },
        ],
      }),
    }))
    const { user } = renderRoute(PATH)
    await user.click(await screen.findByRole('tab', { name: 'Documents (2)' }))
    const table = await screen.findByRole('table', { name: 'Documents' })
    expect(within(table).getByRole('link', { name: 'acme-deck.pdf' })).toHaveAttribute('href', `/api/v1/documents/${IDS.document}/file`)
    expect(within(table).getByText('1,200 hidden characters')).toBeInTheDocument()
    expect(within(table).getByText('The file could not be read.')).toBeInTheDocument()
    expect(within(table).getByText('Parsed')).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    mockApi(routes({ [DEAL]: deal({ documents: [] }) }))
    renderRoute(`${PATH}?tab=documents`)
    expect(await screen.findByText('No documents yet')).toBeInTheDocument()
  })
})
