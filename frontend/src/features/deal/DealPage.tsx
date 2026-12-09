import { useParams, useSearchParams } from 'react-router'

import type { Deal } from '@/api/types'
import { Breadcrumbs } from '@/components/Breadcrumbs'
import { NotFoundPage } from '@/components/Page'
import { ErrorState, InlineError, LoadingState } from '@/components/PageStates'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

import { ChatTab } from '../chat/ChatTab'
import { MemoTab } from '../memo/MemoTab'
import { TriageTab } from '../memo/TriageTab'
import { isNotFound } from '../memo/useDealMemo'
import { SourceViewerProvider } from '../sources/SourceViewerProvider'
import { AddDocumentsDialog } from './AddDocumentsDialog'
import { DealHeader } from './DealHeader'
import { DocumentsTab } from './DocumentsTab'
import { isActiveStatus } from './labels'
import { RunPanel } from './RunPanel'
import { useDeal, useStartDeepRun } from './useDeal'

const TABS = ['triage', 'memo', 'documents', 'chat'] as const
type Tab = (typeof TABS)[number]

function useTab(): [Tab, (tab: string) => void] {
  const [params, setParams] = useSearchParams()
  const tab = TABS.find((item) => item === params.get('tab')) ?? 'triage'
  return [tab, (next) => setParams(next === 'triage' ? {} : { tab: next }, { replace: true })]
}

function DealWorkspace({ deal }: { readonly deal: Deal }) {
  const [tab, setTab] = useTab()
  const deep = useStartDeepRun(deal.id)
  const deepRunning = deal.runs.some((run) => run.tier === 'deep' && isActiveStatus(run.status))
  const runDeep = () => deep.mutate()
  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <Breadcrumbs items={[{ label: 'Pipeline', to: '/' }, { label: deal.name }]} />
      <DealHeader deal={deal} />
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={runDeep} disabled={deep.isPending || deepRunning}>
          {deepRunning ? 'Deep research running…' : 'Run deep research'}
        </Button>
        <AddDocumentsDialog dealId={deal.id} />
        <InlineError error={deep.error} />
      </div>
      <RunPanel deal={deal} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList aria-label="Deal views">
          <TabsTrigger value="triage">Triage</TabsTrigger>
          <TabsTrigger value="memo">Memo</TabsTrigger>
          <TabsTrigger value="documents">Documents ({deal.documents.length})</TabsTrigger>
          <TabsTrigger value="chat">Chat</TabsTrigger>
        </TabsList>
        <TabsContent value="triage">
          <TriageTab dealId={deal.id} />
        </TabsContent>
        <TabsContent value="memo">
          <MemoTab dealId={deal.id} onRunDeep={runDeep} runDisabled={deep.isPending || deepRunning} />
        </TabsContent>
        <TabsContent value="documents">
          <DocumentsTab documents={deal.documents} />
        </TabsContent>
        <TabsContent value="chat">
          <ChatTab dealId={deal.id} />
        </TabsContent>
      </Tabs>
    </div>
  )
}

export function DealPage() {
  const { dealId = '' } = useParams()
  const deal = useDeal(dealId)
  if (deal.isPending) return <LoadingState label="Loading the deal…" />
  if (isNotFound(deal.error)) return <NotFoundPage what="deal" />
  if (!deal.data) {
    return (
      <div className="mx-auto max-w-xl p-8">
        <ErrorState error={deal.error} title="Could not load this deal." onRetry={() => void deal.refetch()} />
      </div>
    )
  }
  return (
    <SourceViewerProvider>
      <DealWorkspace deal={deal.data} />
    </SourceViewerProvider>
  )
}
