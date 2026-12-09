import { screen, waitFor, within } from '@testing-library/react'

import { auditEntry, me, settings, template, usage, user } from '@/test/fixtures'
import { apiError, mockApi, pending, reply, sequence } from '@/test/mockApi'
import { renderRoute } from '@/test/render'

import { moveItem } from './templateSchema'

const ADMIN = { 'GET /me': me('admin') }

describe('Admin access', () => {
  it('keeps other roles out without calling admin APIs', async () => {
    const api = mockApi({ 'GET /me': me('partner') })
    renderRoute('/admin')
    expect(await screen.findByText('Admins only')).toBeInTheDocument()
    expect(api.calls.filter((call) => call.path.startsWith('/admin'))).toHaveLength(0)
  })

  it('switches between sections', async () => {
    mockApi({ ...ADMIN, 'GET /admin/settings': settings(), 'GET /admin/usage': usage() })
    const { user: actor, router } = renderRoute('/admin')
    await screen.findByRole('form', { name: 'Firm settings' })
    await actor.click(screen.getByRole('tab', { name: 'Usage' }))
    expect(router.state.location.search).toBe('?tab=usage')
    expect(await screen.findByText('Spend')).toBeInTheDocument()
  })
})

describe('SettingsTab', () => {
  it('shows the intake address with a copy button', async () => {
    mockApi({ ...ADMIN, 'GET /admin/settings': settings() })
    const { user: actor } = renderRoute('/admin')
    expect(await screen.findByLabelText('Intake email address')).toHaveTextContent('deals+abc123@in.example.test')
    await actor.click(screen.getByRole('button', { name: 'Copy' }))
    expect(await screen.findByText('Copied.')).toBeInTheDocument()
    await expect(navigator.clipboard.readText()).resolves.toBe('deals+abc123@in.example.test')
  })

  it('says when copying is not possible', async () => {
    mockApi({ ...ADMIN, 'GET /admin/settings': settings() })
    const { user: actor } = renderRoute('/admin')
    await screen.findByLabelText('Intake email address')
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'))
    await actor.click(screen.getByRole('button', { name: 'Copy' }))
    expect(await screen.findByText(/Could not copy/)).toBeInTheDocument()
  })

  it('validates, then sends only what changed; the secret is write-only', async () => {
    const api = mockApi({
      ...ADMIN,
      'GET /admin/settings': settings(),
      'PATCH /admin/settings': reply(200, settings({ monthly_budget_usd: '750.00', retention_days: null, crm_url: 'https://crm.example/hook', crm_secret_set: true, auto_deep_on_prioritize: true })),
    })
    const { user: actor } = renderRoute('/admin')
    const form = await screen.findByRole('form', { name: 'Firm settings' })
    expect(within(form).getByLabelText('Monthly budget (USD)')).toHaveValue('500')
    expect(within(form).getByText('No secret set. 16 to 200 characters.')).toBeInTheDocument()

    await actor.clear(within(form).getByLabelText('Monthly budget (USD)'))
    await actor.type(within(form).getByLabelText('Monthly budget (USD)'), 'lots')
    await actor.clear(within(form).getByLabelText('Retention (days)'))
    await actor.type(within(form).getByLabelText('Retention (days)'), '7')
    await actor.type(within(form).getByLabelText('Webhook URL'), 'http://crm.example/hook')
    await actor.type(within(form).getByLabelText('Signing secret'), 'short')
    await actor.click(within(form).getByRole('button', { name: 'Save settings' }))
    expect(within(form).getByText(/Enter an amount in dollars/)).toBeInTheDocument()
    expect(within(form).getByText(/whole number of days from 30 to 3650/)).toBeInTheDocument()
    expect(within(form).getByText('The webhook address must start with https://.')).toBeInTheDocument()
    expect(within(form).getByText('The signing secret must be 16 to 200 characters.')).toBeInTheDocument()
    expect(api.callsTo('PATCH /admin/settings')).toHaveLength(0)

    await actor.clear(within(form).getByLabelText('Monthly budget (USD)'))
    await actor.type(within(form).getByLabelText('Monthly budget (USD)'), '750')
    await actor.clear(within(form).getByLabelText('Retention (days)'))
    await actor.clear(within(form).getByLabelText('Webhook URL'))
    await actor.type(within(form).getByLabelText('Webhook URL'), 'https://crm.example/hook')
    await actor.clear(within(form).getByLabelText('Signing secret'))
    await actor.type(within(form).getByLabelText('Signing secret'), 'a-very-long-signing-secret')
    await actor.click(within(form).getByLabelText(/Run deep research automatically/))
    await actor.click(within(form).getByRole('button', { name: 'Save settings' }))

    await waitFor(() => expect(api.callsTo('PATCH /admin/settings')).toHaveLength(1))
    expect(api.callsTo('PATCH /admin/settings')[0]?.json).toEqual({
      monthly_budget_usd: '750',
      auto_deep_on_prioritize: true,
      clear_retention: true,
      crm_url: 'https://crm.example/hook',
      crm_secret: 'a-very-long-signing-secret',
    })
    const saved = await screen.findByRole('form', { name: 'Firm settings' })
    expect(await within(saved).findByText('A secret is set. Type a new one to replace it.')).toBeInTheDocument()
    expect(within(saved).getByLabelText('Signing secret')).toHaveValue('')
    expect(screen.getByText('Secret set')).toBeInTheDocument()
  })

  it('sends a new retention period, and disables the CRM', async () => {
    const api = mockApi({
      ...ADMIN,
      'GET /admin/settings': settings({ crm_url: 'https://crm.example/hook', crm_secret_set: true, retention_days: null }),
      'PATCH /admin/settings': sequence(reply(200, settings({ retention_days: 90, crm_url: 'https://crm.example/hook', crm_secret_set: true })), reply(200, settings())),
    })
    const { user: actor } = renderRoute('/admin')
    const form = await screen.findByRole('form', { name: 'Firm settings' })
    await actor.type(within(form).getByLabelText('Retention (days)'), '90')
    await actor.click(within(form).getByRole('button', { name: 'Save settings' }))
    await waitFor(() => expect(api.callsTo('PATCH /admin/settings')[0]?.json).toEqual({ retention_days: 90 }))

    await actor.click(await screen.findByRole('button', { name: 'Disable CRM' }))
    await waitFor(() => expect(api.callsTo('PATCH /admin/settings')[1]?.json).toEqual({ crm_disable: true }))
    expect(await screen.findByText('The CRM webhook is off.')).toBeInTheDocument()
  })

  it('shows loading and error states', async () => {
    mockApi({ ...ADMIN, 'GET /admin/settings': pending() })
    const first = renderRoute('/admin')
    expect(await screen.findByText('Loading settings…')).toBeInTheDocument()
    first.unmount()
    mockApi({ ...ADMIN, 'GET /admin/settings': apiError(500, 'Settings unavailable.') })
    renderRoute('/admin')
    expect(await screen.findByRole('alert')).toHaveTextContent('Settings unavailable.')
  })
})

describe('TemplateTab', () => {
  const PATH = '/admin?tab=template'

  it('edits, reorders, validates and publishes sections', async () => {
    const api = mockApi({ ...ADMIN, 'GET /admin/template': [template()], 'POST /admin/template': reply(201, template({ version: 3 })) })
    const { user: actor } = renderRoute(PATH)
    const form = await screen.findByRole('form', { name: 'Memo template' })
    expect(within(form).getAllByRole('listitem')).toHaveLength(2)
    expect(within(form).getByRole('button', { name: 'Move Company overview up' })).toBeDisabled()

    await actor.click(within(form).getByRole('button', { name: 'Add section' }))
    const added = within(form).getByRole('listitem', { name: 'Section 3' })
    await actor.type(within(added).getByLabelText('Key'), 'Team')
    await actor.click(within(form).getByRole('button', { name: 'Publish new version' }))
    expect(within(added).getByText(/Use lower_snake_case/)).toBeInTheDocument()
    expect(within(added).getByText('Enter a title.')).toBeInTheDocument()
    expect(within(added).getByText('Say what this section covers.')).toBeInTheDocument()

    await actor.clear(within(added).getByLabelText('Key'))
    await actor.type(within(added).getByLabelText('Key'), 'team')
    await actor.type(within(added).getByLabelText('Title'), 'Risks')
    await actor.type(within(added).getByLabelText('Guidance'), 'What could go wrong.')
    await actor.click(within(form).getByRole('button', { name: 'Publish new version' }))
    expect(within(added).getByText('Each key must be unique.')).toBeInTheDocument()
    expect(api.callsTo('POST /admin/template')).toHaveLength(0)

    await actor.clear(within(added).getByLabelText('Key'))
    await actor.type(within(added).getByLabelText('Key'), 'risks')
    await actor.click(within(form).getByRole('button', { name: 'Move Risks up' }))
    await actor.click(within(form).getByRole('button', { name: 'Remove Team' }))
    await actor.click(within(form).getByRole('button', { name: 'Publish new version' }))

    expect(await screen.findByText('Version 3 published.')).toBeInTheDocument()
    expect(api.callsTo('POST /admin/template')[0]?.json).toEqual({
      template: {
        sections: [
          { key: 'overview', title: 'Company overview', guidance: 'What the company does.' },
          { key: 'risks', title: 'Risks', guidance: 'What could go wrong.' },
        ],
      },
    })
    const history = screen.getByRole('list', { name: 'Template versions' })
    expect(within(history).getByText('Version 2')).toBeInTheDocument()
  })

  it('shows loading and error states', async () => {
    mockApi({ ...ADMIN, 'GET /admin/template': apiError(500, 'No template.') })
    renderRoute(PATH)
    expect(await screen.findByRole('alert')).toHaveTextContent('No template.')
  })

  it('moves items without mutating them', () => {
    const items = ['a', 'b', 'c'] as const
    expect(moveItem(items, 0, 2)).toEqual(['b', 'c', 'a'])
    expect(moveItem(items, 2, 0)).toEqual(['c', 'a', 'b'])
    expect(moveItem(items, 0, -1)).toEqual(['a', 'b', 'c'])
    expect(moveItem(items, 5, 1)).toEqual(['a', 'b', 'c'])
    expect(items).toEqual(['a', 'b', 'c'])
  })
})

describe('UsersTab', () => {
  const PATH = '/admin?tab=users'
  const other = user({ id: 'u2', name: 'Blake Ortiz', email: 'blake@example.test', role: 'associate' })

  it('lists users; changes a role and deactivates, but not for yourself', async () => {
    const api = mockApi({
      'GET /me': { ...me('admin') },
      'GET /admin/users': [user({ role: 'admin' }), other],
      'PATCH /admin/users/u2': reply(200, other),
    })
    const { user: actor } = renderRoute(PATH)
    const table = await screen.findByRole('table', { name: 'Users' })
    expect(within(table).getByText('(you)')).toBeInTheDocument()
    expect(within(table).getByRole('combobox', { name: 'Role of Avery Lin' })).toBeDisabled()
    expect(within(table).getByRole('button', { name: 'Deactivate Avery Lin' })).toBeDisabled()

    await actor.selectOptions(within(table).getByRole('combobox', { name: 'Role of Blake Ortiz' }), 'partner')
    await waitFor(() => expect(api.callsTo('PATCH /admin/users/u2')[0]?.json).toEqual({ role: 'partner' }))
    await actor.click(within(table).getByRole('button', { name: 'Deactivate Blake Ortiz' }))
    await waitFor(() => expect(api.callsTo('PATCH /admin/users/u2')[1]?.json).toEqual({ is_active: false }))
  })

  it('offers to reactivate a deactivated user and shows a refusal', async () => {
    mockApi({ ...ADMIN, 'GET /admin/users': [user({ id: 'u2', name: 'Blake Ortiz', is_active: false })], 'PATCH /admin/users/u2': apiError(409, 'Not allowed.') })
    const { user: actor } = renderRoute(PATH)
    expect(await screen.findByText('Deactivated')).toBeInTheDocument()
    await actor.click(screen.getByRole('button', { name: 'Reactivate Blake Ortiz' }))
    expect(await screen.findByText('Not allowed.')).toBeInTheDocument()
  })

  it('adds a user after validating the form', async () => {
    const api = mockApi({ ...ADMIN, 'GET /admin/users': [user({ role: 'admin' })], 'POST /admin/users': reply(201, other) })
    const { user: actor } = renderRoute(PATH)
    await actor.click(await screen.findByRole('button', { name: 'Add user' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add a user' })
    await actor.type(within(dialog).getByLabelText('Initial password'), 'short')
    await actor.click(within(dialog).getByRole('button', { name: 'Add user' }))
    expect(within(dialog).getByText('Enter a valid email address.')).toBeInTheDocument()
    expect(within(dialog).getByText('Enter a name.')).toBeInTheDocument()
    expect(within(dialog).getByText('Use at least 12 characters.')).toBeInTheDocument()
    expect(api.callsTo('POST /admin/users')).toHaveLength(0)

    await actor.type(within(dialog).getByLabelText('Email'), 'blake@example.test')
    await actor.type(within(dialog).getByLabelText('Name'), 'Blake Ortiz')
    await actor.selectOptions(within(dialog).getByLabelText('Role'), 'partner')
    await actor.type(within(dialog).getByLabelText('Initial password'), '-and-longer-now')
    await actor.click(within(dialog).getByRole('button', { name: 'Add user' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(api.callsTo('POST /admin/users')[0]?.json).toEqual({ email: 'blake@example.test', name: 'Blake Ortiz', role: 'partner', password: 'short-and-longer-now' })
  })
})

describe('UsageTab', () => {
  it('shows spend against budget, runs by tier, citation failures and feedback', async () => {
    mockApi({ ...ADMIN, 'GET /admin/usage': usage() })
    renderRoute('/admin?tab=usage')
    expect(await screen.findByText('$120.50')).toBeInTheDocument()
    expect(screen.getByText('of $500.00 this month')).toBeInTheDocument()
    expect(screen.getByRole('meter', { name: 'Share of the monthly budget spent' })).toHaveAttribute('aria-valuenow', '24')
    const runs = screen.getByRole('table', { name: 'Runs by tier' })
    expect(within(runs).getByText('Deep')).toBeInTheDocument()
    expect(within(runs).getByText('$6.20')).toBeInTheDocument()
    expect(screen.getByText('4.2%')).toBeInTheDocument()
    expect(screen.getByText('Correct')).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
  })

  it('handles a quiet month', async () => {
    mockApi({ ...ADMIN, 'GET /admin/usage': usage({ runs_by_tier: {}, average_cost_by_tier: {}, citation_failure_rate: null, feedback_counts: {}, monthly_budget_usd: '0' }) })
    renderRoute('/admin?tab=usage')
    expect(await screen.findByText('No completed runs this month.')).toBeInTheDocument()
    expect(screen.getByText('No feedback yet.')).toBeInTheDocument()
    expect(screen.getByText('—')).toBeInTheDocument()
  })
})

describe('AuditTab', () => {
  it('pages to older entries with before=<last id>', async () => {
    const first = Array.from({ length: 50 }, (_, index) => auditEntry(200 - index))
    const api = mockApi({
      ...ADMIN,
      'GET /admin/audit': (request: { query: URLSearchParams }) =>
        request.query.get('before') === '151' ? [auditEntry(150, { action: 'user.created', actor_id: null, entity_id: null, detail: { role: 'partner', n: 1 } })] : first,
    })
    const { user: actor } = renderRoute('/admin?tab=audit')
    const table = await screen.findByRole('table', { name: 'Audit log' })
    expect(within(table).getAllByRole('row')).toHaveLength(51)
    expect(within(table).getAllByText('stage: diligence')).toHaveLength(50)
    await actor.click(screen.getByRole('button', { name: 'Older entries' }))
    expect(await screen.findByText('user.created')).toBeInTheDocument()
    expect(screen.getByText('System')).toBeInTheDocument()
    expect(screen.getByText('role: partner · n: 1')).toBeInTheDocument()
    expect(api.callsTo('GET /admin/audit').at(-1)?.query.get('before')).toBe('151')
    expect(screen.queryByRole('button', { name: 'Older entries' })).toBeNull()
  })

  it('shows an empty log', async () => {
    mockApi({ ...ADMIN, 'GET /admin/audit': [] })
    renderRoute('/admin?tab=audit')
    expect(await screen.findByText('Nothing recorded yet')).toBeInTheDocument()
  })
})

