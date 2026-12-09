import { Page } from '@/components/Page'
import { EmptyState, ErrorState, InlineError, LoadingState } from '@/components/PageStates'
import { Button } from '@/components/ui/button'

import { DealsTable } from './DealsTable'
import { PipelineFilters } from './PipelineFilters'
import { SubmitDealDialog } from './SubmitDealDialog'
import { usePipeline, usePipelineFilters } from './usePipeline'

function PipelineBody({ filtered }: { readonly filtered: boolean }) {
  const { filters } = usePipelineFilters()
  const deals = usePipeline(filters)
  if (deals.isPending) return <LoadingState label="Loading deals…" />
  if (deals.isError && !deals.data) return <ErrorState error={deals.error} title="Could not load the pipeline." onRetry={() => void deals.refetch()} />
  const items = deals.data.pages.flatMap((page) => page.items)
  if (items.length === 0) {
    return (
      <EmptyState title={filtered ? 'No deals match these filters' : 'No deals yet'}>
        {filtered ? 'Try another fit label, stage or search.' : 'Submit a deck, or forward one to your intake address.'}
      </EmptyState>
    )
  }
  return (
    <div className="space-y-3">
      <DealsTable deals={items} />
      <InlineError error={deals.isFetchNextPageError ? deals.error : null} />
      {deals.hasNextPage ? (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={() => void deals.fetchNextPage()} disabled={deals.isFetchingNextPage}>
            {deals.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        </div>
      ) : null}
    </div>
  )
}

export function PipelinePage() {
  const { filters, setFilter } = usePipelineFilters()
  const filtered = Boolean(filters.fit || filters.stage || filters.q)
  return (
    <Page title="Pipeline" actions={<SubmitDealDialog />}>
      <PipelineFilters filters={filters} onChange={setFilter} />
      <PipelineBody filtered={filtered} />
    </Page>
  )
}
