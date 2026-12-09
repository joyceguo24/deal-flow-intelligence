import { documentFileUrl } from '@/api/deals'
import type { DealDocument } from '@/api/types'
import { EmptyState } from '@/components/PageStates'
import { StatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Table, Td, Th } from '@/components/ui/table'
import { formatDateTime, humanize } from '@/lib/format'

function DocumentRow({ document }: { readonly document: DealDocument }) {
  return (
    <tr>
      <Td>
        <a href={documentFileUrl(document.id)} download className="font-medium text-brand hover:underline">
          {document.filename}
        </a>
        <div className="text-xs text-ink-muted">{humanize(document.kind)}</div>
      </Td>
      <Td>
        <StatusBadge status={document.status} />
        {document.error ? <div className="mt-1 text-xs text-red-800">{document.error}</div> : null}
      </Td>
      <Td>{document.page_count ?? '—'}</Td>
      <Td>
        {document.hidden_text_chars > 0 ? (
          <Badge tone="warning">{document.hidden_text_chars.toLocaleString()} hidden characters</Badge>
        ) : (
          <span className="text-ink-faint">None</span>
        )}
      </Td>
      <Td className="whitespace-nowrap text-ink-muted">{formatDateTime(document.created_at)}</Td>
    </tr>
  )
}

export function DocumentsTab({ documents }: { readonly documents: readonly DealDocument[] }) {
  if (documents.length === 0) return <EmptyState title="No documents yet">Add the deck or data room files.</EmptyState>
  return (
    <Table aria-label="Documents">
      <thead>
        <tr>
          <Th>File</Th>
          <Th>Status</Th>
          <Th>Pages</Th>
          <Th>Hidden text</Th>
          <Th>Added</Th>
        </tr>
      </thead>
      <tbody>
        {documents.map((document) => (
          <DocumentRow key={document.id} document={document} />
        ))}
      </tbody>
    </Table>
  )
}
