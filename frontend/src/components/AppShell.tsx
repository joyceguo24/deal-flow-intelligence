import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { NavLink, useNavigate } from 'react-router'

import { logout } from '@/api/auth'
import type { Me } from '@/api/types'
import { cn } from '@/lib/cn'
import { isAdmin, roleLabel } from '@/lib/roles'

import { InlineError } from './PageStates'
import { Button } from './ui/button'

function navClass({ isActive }: { isActive: boolean }): string {
  return cn('rounded px-2 py-1 text-sm', isActive ? 'bg-brand-soft font-medium text-brand' : 'text-ink-muted hover:text-ink')
}

function useSignOut() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: logout,
    onSuccess: () => {
      queryClient.clear()
      navigate('/login', { replace: true })
    },
  })
}

interface AppShellProps {
  readonly me: Me
  readonly children: ReactNode
}

export function AppShell({ me, children }: AppShellProps) {
  const signOut = useSignOut()
  return (
    <div className="flex h-full flex-col">
      <header className="flex h-12 shrink-0 items-center gap-6 border-b border-paper-line bg-paper px-4">
        <span className="font-semibold">VC Intelligence</span>
        <nav aria-label="Main" className="flex items-center gap-1">
          <NavLink to="/" end className={navClass}>
            Pipeline
          </NavLink>
          {/* Shown to admins only; the route is guarded as well, and the server enforces the role. */}
          {isAdmin(me.user.role) ? (
            <NavLink to="/admin" className={navClass}>
              Admin
            </NavLink>
          ) : null}
        </nav>
        <div className="ml-auto flex items-center gap-3">
          <InlineError error={signOut.error} />
          <span className="text-sm text-ink-muted">
            {me.user.name} · {roleLabel(me.user.role)} · {me.firm_name}
          </span>
          <Button variant="secondary" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
            Sign out
          </Button>
        </div>
      </header>
      <main className="min-h-0 flex-1 overflow-auto">{children}</main>
    </div>
  )
}
