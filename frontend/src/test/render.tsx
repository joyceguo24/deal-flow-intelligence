import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router'

import { routes as appRoutes } from '@/routes'

export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

/**
 * Render the whole app (or the given routes) at a path, with a fresh query cache. Tests that
 * need the app's own retry settings can pass their own client.
 */
export function renderRoute(path: string, routes: RouteObject[] = appRoutes, queryClient: QueryClient = createTestQueryClient()) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const view = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { ...view, router, queryClient, user: userEvent.setup() }
}

/** Render one element inside a router and query cache. */
export function renderElement(element: ReactElement, path = '/', queryClient?: QueryClient) {
  return renderRoute(path, [{ path: '*', element }], queryClient)
}
