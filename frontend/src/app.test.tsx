import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'

import { createApp } from '@/app'
import { me } from '@/test/fixtures'
import { apiError, mockApi, sequence } from '@/test/mockApi'

describe('createApp', () => {
  it('forgets cached data and goes to sign in, remembering the page, when a request comes back 401', async () => {
    mockApi({
      'GET /me': sequence(me(), apiError(401, 'Session ended.', 'unauthenticated')),
      'GET /deals': sequence({ items: [], next_cursor: null }, apiError(401, 'Session ended.', 'unauthenticated')),
    })
    const { router, queryClient } = createApp((routes) => createMemoryRouter(routes, { initialEntries: ['/?fit=pass'] }))
    render(
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    )
    await screen.findByText('No deals match these filters')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Consider' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent('/?fit=consider')}`)
  })
})
