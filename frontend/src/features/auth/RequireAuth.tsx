import { Navigate, Outlet, useLocation } from 'react-router'

import { isUnauthenticated } from '@/api/errors'
import { AppShell } from '@/components/AppShell'
import { EmptyState, ErrorState, LoadingState } from '@/components/PageStates'
import { isAdmin } from '@/lib/roles'
import { loginPathFor } from '@/lib/safeNavigation'

import { useMe } from './useSession'

/** Everything behind this needs a session. A 401 sends the user to sign in and back. */
export function RequireAuth() {
  const location = useLocation()
  const me = useMe()

  if (me.isPending) return <LoadingState label="Loading your account…" />
  if (isUnauthenticated(me.error)) {
    return <Navigate to={loginPathFor(`${location.pathname}${location.search}`)} replace />
  }
  // Gate on data, not on error: a failed background refresh must not tear the app down.
  if (!me.data) {
    return (
      <div className="mx-auto max-w-xl p-8">
        <ErrorState error={me.error} title="Could not load your account." onRetry={() => void me.refetch()} />
      </div>
    )
  }
  return (
    <AppShell me={me.data}>
      <Outlet />
    </AppShell>
  )
}

/** Hides admin screens from other roles. The server enforces the real check. */
export function RequireAdmin() {
  const me = useMe()
  if (!isAdmin(me.data?.user.role)) {
    return (
      <div className="mx-auto max-w-xl p-8">
        <EmptyState title="Admins only">You do not have permission to open this page.</EmptyState>
      </div>
    )
  }
  return <Outlet />
}
