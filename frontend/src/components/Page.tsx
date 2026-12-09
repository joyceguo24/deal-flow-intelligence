import type { ReactNode } from 'react'

import { EmptyState } from './PageStates'

interface PageProps {
  readonly title: string
  readonly breadcrumbs?: ReactNode
  readonly actions?: ReactNode
  readonly children: ReactNode
}

/** The standard padded page with a title row. The review workspace does not use it. */
export function Page({ title, breadcrumbs, actions, children }: PageProps) {
  return (
    <div className="mx-auto max-w-6xl space-y-4 p-6">
      {breadcrumbs}
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-xl font-semibold">{title}</h1>
        {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </div>
  )
}

export function NotFoundPage({ what = 'page' }: { readonly what?: string }) {
  return (
    <div className="mx-auto max-w-xl p-8">
      <EmptyState title={`That ${what} does not exist.`}>Check the address, or go back to the pipeline.</EmptyState>
    </div>
  )
}
