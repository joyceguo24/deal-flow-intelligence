import { useState, type ReactNode } from 'react'

import { SourceViewer } from './SourceViewer'
import { SourceViewerContext, type SourceTarget } from './sourceViewerContext'

/** Holds the one source viewer of a page; anything below can open it with useOpenSource(). */
export function SourceViewerProvider({ children }: { readonly children: ReactNode }) {
  const [target, setTarget] = useState<SourceTarget | null>(null)
  return (
    <SourceViewerContext.Provider value={setTarget}>
      {children}
      <SourceViewer target={target} onClose={() => setTarget(null)} />
    </SourceViewerContext.Provider>
  )
}
