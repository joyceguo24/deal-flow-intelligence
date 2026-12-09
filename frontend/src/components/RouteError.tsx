import { useRouteError } from 'react-router'

import { Button } from './ui/button'

/**
 * Shown when a screen fails to render or its code fails to load (for example a tab left open
 * across a release asks for a code file that no longer exists). Reloading fetches the
 * current version. The underlying error is never shown: it may contain internal detail.
 */
export function RouteError() {
  useRouteError()
  return (
    <div role="alert" className="mx-auto mt-16 max-w-xl rounded-lg border border-red-200 bg-red-50 p-6 text-sm text-red-900">
      <p className="font-medium">This page could not be shown.</p>
      <p className="mt-1">Something went wrong while loading it. Reload the page to try again.</p>
      <Button variant="secondary" size="sm" className="mt-3" onClick={() => window.location.reload()}>
        Reload
      </Button>
    </div>
  )
}
