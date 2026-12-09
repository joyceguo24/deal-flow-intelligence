import type { Thesis } from '@/api/types'
import { ErrorState, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'

import { ThesisForm } from './ThesisForm'
import { usePublishThesis, useThesisVersions } from './useAdmin'
import { VersionHistory } from './VersionHistory'

function describe(thesis: Thesis) {
  const summary = thesis.criteria.summary
  return <p className="whitespace-pre-wrap">{typeof summary === 'string' ? summary : 'No summary.'}</p>
}

export function ThesisTab() {
  const versions = useThesisVersions()
  const publish = usePublishThesis()
  if (versions.isPending) return <LoadingState label="Loading the thesis…" />
  if (!versions.data) return <ErrorState error={versions.error} title="Could not load the thesis." onRetry={() => void versions.refetch()} />
  const latest = versions.data[0]
  return (
    <div className="space-y-8">
      <Section title="Thesis">
        <p className="text-sm text-ink-muted">
          Triage scores every deal against this. Publishing creates version {(latest?.version ?? 0) + 1}; past runs keep the version they used.
        </p>
        {publish.isSuccess ? (
          <p role="status" className="text-sm text-green-800">
            Version {publish.data.version} published.
          </p>
        ) : null}
        <ThesisForm key={latest?.version ?? 0} initial={latest?.criteria} onPublish={(criteria) => publish.mutate(criteria)} publishing={publish.isPending} error={publish.error} />
      </Section>
      <Section title="Version history">
        <VersionHistory label="Thesis versions" versions={versions.data} describe={describe} />
      </Section>
    </div>
  )
}
