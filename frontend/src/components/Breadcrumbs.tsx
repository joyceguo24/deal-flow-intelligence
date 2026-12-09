import { Fragment } from 'react'
import { Link } from 'react-router'

export interface Crumb {
  readonly label: string
  readonly to?: string
}

export function Breadcrumbs({ items }: { readonly items: readonly Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-2 text-sm">
      {items.map((item, index) => (
        <Fragment key={`${index}:${item.label}`}>
          {index > 0 ? (
            <span aria-hidden="true" className="text-ink-faint">
              ›
            </span>
          ) : null}
          {item.to ? (
            <Link to={item.to} className="truncate text-brand hover:underline">
              {item.label}
            </Link>
          ) : (
            <span aria-current="page" className="truncate font-medium text-ink">
              {item.label}
            </span>
          )}
        </Fragment>
      ))}
    </nav>
  )
}
