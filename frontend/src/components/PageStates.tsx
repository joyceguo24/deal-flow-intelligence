import type { ReactNode } from 'react'

import { errorMessage } from '@/api/errors'
import { cn } from '@/lib/cn'

import { Button } from './ui/button'

interface StateProps {
  readonly className?: string
}

export function LoadingState({ label = 'Loading…', className }: StateProps & { readonly label?: string }) {
  return (
    <div role="status" aria-live="polite" className={cn('p-8 text-center text-sm text-ink-muted', className)}>
      {label}
    </div>
  )
}

interface EmptyStateProps extends StateProps {
  readonly title: string
  readonly children?: ReactNode
}

export function EmptyState({ title, children, className }: EmptyStateProps) {
  return (
    <div className={cn('rounded-lg border border-dashed border-paper-line bg-paper p-8 text-center', className)}>
      <p className="text-sm font-medium text-ink">{title}</p>
      {children ? <div className="mt-2 text-sm text-ink-muted">{children}</div> : null}
    </div>
  )
}

interface ErrorStateProps extends StateProps {
  readonly error: unknown
  readonly title?: string
  readonly onRetry?: () => void
}

export function ErrorState({ error, title = 'Could not load this.', onRetry, className }: ErrorStateProps) {
  return (
    <div role="alert" className={cn('rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900', className)}>
      <p className="font-medium">{title}</p>
      <p className="mt-1">{errorMessage(error)}</p>
      {onRetry ? (
        <Button variant="secondary" size="sm" className="mt-3" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  )
}

/** An inline error line for forms and action buttons. */
export function InlineError({ error, className }: StateProps & { readonly error: unknown }) {
  if (!error) return null
  return (
    <p role="alert" className={cn('text-sm text-red-800', className)}>
      {typeof error === 'string' ? error : errorMessage(error)}
    </p>
  )
}
