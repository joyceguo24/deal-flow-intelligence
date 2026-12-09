import { createContext, useContext } from 'react'

/** What to show: a source, and optionally the cited range to highlight. */
export interface SourceTarget {
  readonly sourceId: string
  readonly charStart?: number | null
  readonly charEnd?: number | null
}

export type OpenSource = (target: SourceTarget) => void

export const SourceViewerContext = createContext<OpenSource | null>(null)

/** Open the source viewer. Must be used under SourceViewerProvider. */
export function useOpenSource(): OpenSource {
  const open = useContext(SourceViewerContext)
  if (!open) throw new Error('useOpenSource must be used inside SourceViewerProvider.')
  return open
}
