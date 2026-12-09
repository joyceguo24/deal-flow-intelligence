import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'

import { getMe, login } from '@/api/auth'
import { queryKeys } from '@/api/queryKeys'
import type { LoginInput } from '@/api/types'
import { InlineError, LoadingState } from '@/components/PageStates'
import { TextField } from '@/components/TextField'
import { Button } from '@/components/ui/button'
import { safeNextPath } from '@/lib/safeNavigation'
import { validate, type FieldErrors } from '@/lib/validation'

import { loginSchema } from './loginSchema'
import { useMe } from './useSession'

function useLogin(onSuccess: () => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: LoginInput) => {
      await login(input)
      // Load the session before leaving, so the next screen does not see a stale 401.
      return queryClient.fetchQuery({ queryKey: queryKeys.me, queryFn: () => getMe(), staleTime: 0 })
    },
    onSuccess,
  })
}

function LoginForm({ next }: { readonly next: string }) {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const signIn = useLogin(() => navigate(next, { replace: true }))

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(loginSchema, { email, password })
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) signIn.mutate(result.data)
  }

  return (
    <form onSubmit={onSubmit} noValidate className="w-96 space-y-4 rounded-lg border border-paper-line bg-paper p-8 shadow-sm">
      <div>
        <h1 className="text-lg font-semibold">VC Intelligence</h1>
        <p className="mt-1 text-sm text-ink-muted">Sign in to continue.</p>
      </div>
      <TextField id="login-email" label="Email" type="email" autoComplete="username" value={email} onChange={setEmail} error={errors.email} />
      <TextField
        id="login-password"
        label="Password"
        type="password"
        autoComplete="current-password"
        value={password}
        onChange={setPassword}
        error={errors.password}
      />
      <InlineError error={signIn.error} />
      <Button type="submit" className="w-full" disabled={signIn.isPending}>
        {signIn.isPending ? 'Signing in…' : 'Sign in'}
      </Button>
    </form>
  )
}

export function LoginPage() {
  const [params] = useSearchParams()
  const next = safeNextPath(params.get('next'))
  const me = useMe()

  if (me.isPending) return <LoadingState label="Checking your session…" />
  if (me.data) return <Navigate to={next} replace />
  return (
    <main className="flex h-full items-center justify-center">
      <LoginForm next={next} />
    </main>
  )
}
