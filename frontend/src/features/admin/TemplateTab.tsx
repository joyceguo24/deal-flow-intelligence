import type { Template } from '@/api/types'
import { ErrorState, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'

import { TemplateEditor } from './TemplateEditor'
import { usePublishTemplate, useTemplateVersions } from './useAdmin'
import { VersionHistory } from './VersionHistory'

function describe(template: Template) {
  return (
    <ol className="list-decimal pl-6">
      {template.sections.map((section, index) => (
        <li key={index}>{typeof section.title === 'string' ? section.title : String(section.key)}</li>
      ))}
    </ol>
  )
}

export function TemplateTab() {
  const versions = useTemplateVersions()
  const publish = usePublishTemplate()
  if (versions.isPending) return <LoadingState label="Loading the memo template…" />
  if (!versions.data) return <ErrorState error={versions.error} title="Could not load the memo template." onRetry={() => void versions.refetch()} />
  const latest = versions.data[0]
  return (
    <div className="space-y-8">
      <Section title="Memo template">
        <p className="text-sm text-ink-muted">Deep research memos follow these sections, in this order.</p>
        {publish.isSuccess ? (
          <p role="status" className="text-sm text-green-800">
            Version {publish.data.version} published.
          </p>
        ) : null}
        <TemplateEditor key={latest?.version ?? 0} initial={latest?.sections} onPublish={(sections) => publish.mutate(sections)} publishing={publish.isPending} error={publish.error} />
      </Section>
      <Section title="Version history">
        <VersionHistory label="Template versions" versions={versions.data} describe={describe} />
      </Section>
    </div>
  )
}
