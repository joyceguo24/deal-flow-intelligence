import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

import { getSource } from '@/api/evidence'
import { queryKeys } from '@/api/queryKeys'
import type { Source } from '@/api/types'
import { ErrorState, LoadingState } from '@/components/PageStates'
import { Badge } from '@/components/ui/badge'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { formatDate, humanize } from '@/lib/format'
import { safeExternalUrl } from '@/lib/safeNavigation'

import { pageAt, splitHighlight } from './highlight'
import type { SourceTarget } from './sourceViewerContext'

function SourceMeta({ source, page }: { readonly source: Source; readonly page: number | null }) {
  const url = safeExternalUrl(source.url)
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
      <dt className="text-ink-muted">Kind</dt>
      <dd>{humanize(source.kind)}</dd>
      {source.publisher ? (
        <>
          <dt className="text-ink-muted">Publisher</dt>
          <dd>{source.publisher}</dd>
        </>
      ) : null}
      <dt className="text-ink-muted">Retrieved</dt>
      <dd>{formatDate(source.retrieved_at)}</dd>
      <dt className="text-ink-muted">Origin</dt>
      <dd className="min-w-0 break-all">
        {source.founder_material ? <Badge tone="warning">Founder material</Badge> : null}
        {url ? (
          <a href={url} target="_blank" rel="noopener noreferrer" className="text-brand hover:underline">
            {url}
          </a>
        ) : null}
        {!source.founder_material && !url ? <span className="text-ink-muted">Uploaded document</span> : null}
      </dd>
      {page !== null ? (
        <>
          <dt className="text-ink-muted">Cited on</dt>
          <dd>Page {page}</dd>
        </>
      ) : null}
    </dl>
  )
}

function SourceText({ source, target }: { readonly source: Source; readonly target: SourceTarget }) {
  const markRef = useRef<HTMLElement>(null)
  const parts = splitHighlight(source.text, target.charStart, target.charEnd)
  useEffect(() => {
    markRef.current?.scrollIntoView({ block: 'center' })
  }, [source.id, target.charStart, target.charEnd])
  return (
    <div className="mt-4 min-h-0 flex-1 overflow-y-auto whitespace-pre-wrap rounded border border-paper-line bg-paper-sunk p-4 text-sm leading-relaxed" data-testid="source-text">
      {parts.before}
      {parts.match ? (
        <mark ref={markRef} aria-label="Cited passage" className="rounded bg-yellow-200 px-0.5 text-ink">
          {parts.match}
        </mark>
      ) : null}
      {parts.after}
    </div>
  )
}

function SourceBody({ target }: { readonly target: SourceTarget }) {
  const source = useQuery({
    queryKey: queryKeys.source(target.sourceId),
    queryFn: ({ signal }) => getSource(target.sourceId, signal),
    staleTime: Infinity,
  })
  if (source.isPending) return <LoadingState label="Loading the source…" />
  if (source.isError) return <ErrorState error={source.error} title="Could not load this source." onRetry={() => void source.refetch()} />
  return (
    <>
      <h3 className="mb-2 font-semibold">{source.data.title}</h3>
      <SourceMeta source={source.data} page={pageAt(source.data.page_starts, target.charStart)} />
      <SourceText source={source.data} target={target} />
    </>
  )
}

interface SourceViewerProps {
  readonly target: SourceTarget | null
  readonly onClose: () => void
}

export function SourceViewer({ target, onClose }: SourceViewerProps) {
  return (
    <Dialog open={target !== null} onOpenChange={(open) => (open ? undefined : onClose())}>
      {target ? (
        <DialogContent placement="side" title="Source" description="The full text of the source, with the cited passage highlighted.">
          <SourceBody target={target} />
        </DialogContent>
      ) : null}
    </Dialog>
  )
}
