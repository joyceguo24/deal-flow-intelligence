import { useState, type FormEvent } from 'react'

import type { TemplateSection } from '@/api/types'
import { InlineError } from '@/components/PageStates'
import { TextField } from '@/components/TextField'
import { Button } from '@/components/ui/button'
import { validate, type FieldErrors } from '@/lib/validation'

import { moveItem, newDraftId, SECTIONS_MAX, templateSchema, toDraftSections, type DraftSection } from './templateSchema'

interface SectionEditorProps {
  readonly section: DraftSection
  readonly index: number
  readonly count: number
  readonly errors: FieldErrors
  readonly onChange: (patch: Partial<DraftSection>) => void
  readonly onMove: (to: number) => void
  readonly onRemove: () => void
}

function SectionEditor({ section, index, count, errors, onChange, onMove, onRemove }: SectionEditorProps) {
  const at = (field: string) => errors[`sections.${index}.${field}`]
  const name = section.title || `Section ${index + 1}`
  return (
    <li className="space-y-3 rounded-lg border border-paper-line bg-paper p-4" aria-label={name}>
      <div className="flex items-center gap-2">
        <span className="text-sm font-medium">{index + 1}.</span>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant="secondary" onClick={() => onMove(index - 1)} disabled={index === 0} aria-label={`Move ${name} up`}>
            ↑ Up
          </Button>
          <Button size="sm" variant="secondary" onClick={() => onMove(index + 1)} disabled={index === count - 1} aria-label={`Move ${name} down`}>
            ↓ Down
          </Button>
          <Button size="sm" variant="danger" onClick={onRemove} disabled={count <= 1} aria-label={`Remove ${name}`}>
            Remove
          </Button>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <TextField id={`${section.id}-key`} label="Key" value={section.key} onChange={(key) => onChange({ key })} error={at('key')} hint="lower_snake_case" />
        <TextField id={`${section.id}-title`} label="Title" value={section.title} onChange={(title) => onChange({ title })} error={at('title')} />
      </div>
      <TextField id={`${section.id}-guidance`} label="Guidance" multiline value={section.guidance} onChange={(guidance) => onChange({ guidance })} error={at('guidance')} />
    </li>
  )
}

interface TemplateEditorProps {
  readonly initial: readonly Readonly<Record<string, unknown>>[] | undefined
  readonly onPublish: (sections: TemplateSection[]) => void
  readonly publishing: boolean
  readonly error: unknown
}

export function TemplateEditor({ initial, onPublish, publishing, error }: TemplateEditorProps) {
  const [sections, setSections] = useState<readonly DraftSection[]>(() => toDraftSections(initial))
  const [errors, setErrors] = useState<FieldErrors>({})
  const update = (id: string, patch: Partial<DraftSection>) => setSections((current) => current.map((s) => (s.id === id ? { ...s, ...patch } : s)))
  const add = () => setSections((current) => [...current, { id: newDraftId(), key: '', title: '', guidance: '' }])
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(templateSchema, { sections: sections.map(({ key, title, guidance }) => ({ key, title, guidance })) })
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) onPublish(result.data.sections)
  }
  return (
    <form onSubmit={onSubmit} noValidate aria-label="Memo template" className="max-w-3xl space-y-4">
      <ol className="space-y-3" aria-label="Sections">
        {sections.map((section, index) => (
          <SectionEditor
            key={section.id}
            section={section}
            index={index}
            count={sections.length}
            errors={errors}
            onChange={(patch) => update(section.id, patch)}
            onMove={(to) => setSections((current) => moveItem(current, index, to))}
            onRemove={() => setSections((current) => current.filter((s) => s.id !== section.id))}
          />
        ))}
      </ol>
      <InlineError error={errors.sections} />
      <InlineError error={error} />
      <div className="flex gap-2">
        <Button variant="secondary" onClick={add} disabled={sections.length >= SECTIONS_MAX}>
          Add section
        </Button>
        <Button type="submit" disabled={publishing}>
          {publishing ? 'Publishing…' : 'Publish new version'}
        </Button>
      </div>
    </form>
  )
}
