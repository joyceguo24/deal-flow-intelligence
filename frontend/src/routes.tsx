import type { RouteObject } from 'react-router'

import { NotFoundPage } from '@/components/Page'
import { LoadingState } from '@/components/PageStates'
import { RouteError } from '@/components/RouteError'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAdmin, RequireAuth } from '@/features/auth/RequireAuth'
import { PipelinePage } from '@/features/pipeline/PipelinePage'

/** The deal workspace and admin screens are loaded on demand. */
export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage />, errorElement: <RouteError /> },
  {
    element: <RequireAuth />,
    errorElement: <RouteError />,
    hydrateFallbackElement: <LoadingState />,
    children: [
      { path: '/', element: <PipelinePage /> },
      {
        path: '/deals/:dealId',
        lazy: async () => ({ Component: (await import('@/features/deal/DealPage')).DealPage }),
      },
      {
        element: <RequireAdmin />,
        children: [
          {
            path: '/admin',
            lazy: async () => ({ Component: (await import('@/features/admin/AdminPage')).AdminPage }),
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
