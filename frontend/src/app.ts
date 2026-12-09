import type { QueryClient } from '@tanstack/react-query'
import { createBrowserRouter, type RouteObject } from 'react-router'

import { createQueryClient } from '@/lib/queryClient'
import { loginPathFor } from '@/lib/safeNavigation'

import { routes } from './routes'

type AppRouter = ReturnType<typeof createBrowserRouter>
type RouterFactory = (routes: RouteObject[]) => AppRouter

export interface App {
  readonly router: AppRouter
  readonly queryClient: QueryClient
}

/**
 * Any 401 means the session ended: forget every cached response and go to sign in,
 * remembering the page. Nothing happens on the sign-in page itself, where a 401 is expected.
 */
function handleUnauthenticated(router: AppRouter, queryClient: QueryClient): void {
  const { pathname, search } = router.state.location
  if (pathname === '/login') return
  queryClient.clear()
  void router.navigate(loginPathFor(`${pathname}${search}`), { replace: true })
}

/** Wire the router and the query cache together. Tests pass a memory-router factory. */
export function createApp(createRouter: RouterFactory = createBrowserRouter): App {
  const router = createRouter(routes)
  const queryClient: QueryClient = createQueryClient(() => handleUnauthenticated(router, queryClient))
  return { router, queryClient }
}
