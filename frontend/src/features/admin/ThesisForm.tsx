import { useState, type FormEvent } from 'react'

import type { ThesisCriteria } from '@/api/types'
import { CheckboxField } from '@/components/CheckboxField'
import { InlineError } from '@/components/PageStates'
import { TextField } from '@/components/TextField'
import { Button } from '@/components/ui/button'
import { validate, type FieldErrors } from '@/lib/validation'

import { initialThesisForm, THESIS_STAGE_LABELS, THESIS_STAGES, thesisSchema, toCriteria, type ThesisForm as Form } from './thesisSchema'

interface ThesisFormProps {
  readonly initial: Readonly<Record<string, unknown>> | undefined
  readonly onPublish: (criteria: ThesisCriteria) => void
  readonly publishing: boolean
  readonly error: unknown
}

function StageChoices({ value, onChange, error }: { readonly value: readonly string[]; readonly onChange: (stages: Form['stages']) => void; readonly error?: string }) {
  const toggle = (stage: (typeof THESIS_STAGES)[number], on: boolean) =>
    onChange(THESIS_STAGES.filter((item) => (item === stage ? on : value.includes(item))))
  return (
    <fieldset aria-describedby={error ? 'thesis-stages-msg' : undefined} className="space-y-1">
      <legend className="text-sm font-medium">Stages</legend>
      <div className="flex flex-wrap gap-4">
        {THESIS_STAGES.map((stage) => (
          <CheckboxField key={stage} id={`stage-${stage}`} label={THESIS_STAGE_LABELS[stage]} checked={value.includes(stage)} onChange={(on) => toggle(stage, on)} />
        ))}
      </div>
      {error ? (
        <p id="thesis-stages-msg" role="alert" className="text-xs text-red-800">
          {error}
        </p>
      ) : null}
    </fieldset>
  )
}

export function ThesisForm({ initial, onPublish, publishing, error }: ThesisFormProps) {
  const [form, setForm] = useState<Form>(() => initialThesisForm(initial))
  const [errors, setErrors] = useState<FieldErrors>({})
  const set = (patch: Partial<Form>) => setForm((current) => ({ ...current, ...patch }))
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(thesisSchema, form)
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) onPublish(toCriteria(result.data))
  }
  const lines = 'One per line.'
  return (
    <form onSubmit={onSubmit} noValidate aria-label="Investment thesis" className="max-w-2xl space-y-4">
      <TextField id="thesis-summary" label="Summary" multiline value={form.summary} onChange={(summary) => set({ summary })} error={errors.summary} />
      <StageChoices value={form.stages} onChange={(stages) => set({ stages })} error={errors.stages} />
      <div className="grid grid-cols-2 gap-4">
        <TextField id="thesis-sectors" label="Sectors" multiline value={form.sectors} onChange={(sectors) => set({ sectors })} error={errors.sectors} hint={lines} />
        <TextField id="thesis-geographies" label="Geographies" multiline value={form.geographies} onChange={(geographies) => set({ geographies })} error={errors.geographies} hint={lines} />
        <TextField id="thesis-must" label="Must-haves" multiline value={form.mustHaves} onChange={(mustHaves) => set({ mustHaves })} error={errors.mustHaves} hint={lines} />
        <TextField id="thesis-breakers" label="Deal-breakers" multiline value={form.dealBreakers} onChange={(dealBreakers) => set({ dealBreakers })} error={errors.dealBreakers} hint={lines} />
        <TextField id="thesis-min" label="Check size minimum (USD)" value={form.checkMin} onChange={(checkMin) => set({ checkMin })} error={errors.checkMin} />
        <TextField id="thesis-max" label="Check size maximum (USD)" value={form.checkMax} onChange={(checkMax) => set({ checkMax })} error={errors.checkMax} />
      </div>
      <InlineError error={error} />
      <Button type="submit" disabled={publishing}>
        {publishing ? 'Publishing…' : 'Publish new version'}
      </Button>
    </form>
  )
}
