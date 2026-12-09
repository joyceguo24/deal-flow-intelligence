import type { ReactElement } from 'react'

import { SourceViewerProvider } from '@/features/sources/SourceViewerProvider'

import { renderElement } from './render'

/** Render one element inside a router, a query cache and the source viewer. */
export function renderWithViewer(element: ReactElement) {
  return renderElement(<SourceViewerProvider>{element}</SourceViewerProvider>)
}
