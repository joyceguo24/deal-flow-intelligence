import { screen, waitFor, within } from '@testing-library/react'

import { IDS, me } from '@/test/fixtures'
import { apiError, mockApi, pending, reply, sequence } from '@/test/mockApi'
import { renderRoute } from '@/test/render'

const UNAUTHENTICATED = apiError(401, 'Sign in to continue.', 'unauthenticated')
const EMPTY_PIPELINE = { items: [], next_cursor: null }

describe('LoginPage', () => {
  it('shows a loading state while the session is checked', async () => {
    mockApi({ 'GET /me': pending() })
    renderRoute('/login')
    expect(await screen.findByText('Checking your session…')).toBeInTheDocument()
  })

  it('validates the form before sending anything', async () => {
    const api = mockApi({ 'GET /me': UNAUTHENTICATED })
    const { user } = renderRoute('/login')
    await user.click(await screen.findByRole('button', { name: 'Sign in' }))
    expect(screen.getByText('Enter a valid email address.')).toBeInTheDocument()
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')
    expect(api.callsTo('POST /auth/login')).toHaveLength(0)
  })

  it('signs in with the CSRF header and goes to the pipeline', async () => {
    const api = mockApi({ 'GET /me': sequence(UNAUTHENTICATED, me()), 'POST /auth/login': me().user, 'GET /deals': EMPTY_PIPELINE })
    const { user, router } = renderRoute('/login')
    expect(await screen.findByRole('heading', { name: 'VC Intelligence' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Email'), ' avery@example.test ')
    await user.type(screen.getByLabelText('Password'), 'a-long-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Pipeline' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    const call = api.callsTo('POST /auth/login')[0]
    expect(call?.json).toEqual({ email: 'avery@example.test', password: 'a-long-password' })
    expect(call?.headers['X-Requested-With']).toBe('vci')
  })

  it('returns to the page the user came from, and never off-site', async () => {
    mockApi({ 'GET /me': sequence(UNAUTHENTICATED, me()), 'POST /auth/login': me().user, [`GET /deals/${IDS.deal}`]: pending() })
    const { user, router } = renderRoute(`/login?next=${encodeURIComponent(`/deals/${IDS.deal}?tab=memo`)}`)
    await user.type(await screen.findByLabelText('Email'), 'avery@example.test')
    await user.type(screen.getByLabelText('Password'), 'a-long-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/deals/${IDS.deal}`))
    expect(router.state.location.search).toBe('?tab=memo')
  })

  it('ignores a next parameter that points off-site', async () => {
    mockApi({ 'GET /me': me(), 'GET /deals': EMPTY_PIPELINE })
    const { router } = renderRoute('/login?next=https%3A%2F%2Fevil.example%2F')
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('shows the server message when the credentials are wrong', async () => {
    mockApi({ 'GET /me': UNAUTHENTICATED, 'POST /auth/login': apiError(401, 'Wrong email or password.', 'invalid_credentials') })
    const { user, router } = renderRoute('/login')
    await user.type(await screen.findByLabelText('Email'), 'avery@example.test')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong email or password.')
    expect(router.state.location.pathname).toBe('/login')
  })
})

describe('RequireAuth', () => {
  it('shows a loading state while the account loads', async () => {
    mockApi({ 'GET /me': pending() })
    renderRoute('/')
    expect(await screen.findByText('Loading your account…')).toBeInTheDocument()
  })

  it('redirects to sign in on 401 and remembers the page', async () => {
    mockApi({ 'GET /me': UNAUTHENTICATED })
    const { router } = renderRoute(`/deals/${IDS.deal}`)
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent(`/deals/${IDS.deal}`)}`)
  })

  it('shows an error with retry when the account cannot be loaded', async () => {
    mockApi({ 'GET /me': sequence(apiError(500, 'The database is down.'), me()), 'GET /deals': EMPTY_PIPELINE })
    const { user } = renderRoute('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('The database is down.')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Pipeline' })).toBeInTheDocument()
  })

  it('shows a not-found page for an unknown route', async () => {
    mockApi({ 'GET /me': me() })
    renderRoute('/nowhere')
    expect(await screen.findByText('That page does not exist.')).toBeInTheDocument()
  })
})

describe('AppShell', () => {
  it('shows the Admin link to admins only', async () => {
    for (const role of ['analyst', 'associate', 'partner'] as const) {
      mockApi({ 'GET /me': me(role), 'GET /deals': EMPTY_PIPELINE })
      const view = renderRoute('/')
      const nav = await screen.findByRole('navigation', { name: 'Main' })
      expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual(['Pipeline'])
      view.unmount()
    }
    mockApi({ 'GET /me': me('admin'), 'GET /deals': EMPTY_PIPELINE })
    renderRoute('/')
    expect(await screen.findByRole('link', { name: 'Admin' })).toHaveAttribute('href', '/admin')
    expect(screen.getByText('Avery Lin · Admin · Juniper Ventures')).toBeInTheDocument()
  })

  it('signs out, clears cached data and returns to sign in', async () => {
    const api = mockApi({ 'GET /me': sequence(me(), UNAUTHENTICATED), 'GET /deals': EMPTY_PIPELINE, 'POST /auth/logout': reply(204) })
    const { user, router, queryClient } = renderRoute('/')
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(api.callsTo('POST /auth/logout')[0]?.headers['X-Requested-With']).toBe('vci')
    expect(queryClient.getQueryData(['deals', 'list', { fit: '', stage: '', q: '' }])).toBeUndefined()
  })

  it('shows an error if signing out fails', async () => {
    mockApi({ 'GET /me': me(), 'GET /deals': EMPTY_PIPELINE, 'POST /auth/logout': apiError(500, 'Could not sign out.') })
    const { user } = renderRoute('/')
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByText('Could not sign out.')).toBeInTheDocument()
  })
})
