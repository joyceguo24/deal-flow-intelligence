import { useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { cn } from '@/lib/cn'

import { FIT_LABELS, STAGE_LABELS, STAGES } from '../deal/labels'
import { FIT_FILTERS, type PipelineFilters as Filters } from './usePipeline'

interface PipelineFiltersProps {
  readonly filters: Filters
  readonly onChange: (key: keyof Filters, value: string) => void
}

function chipLabel(fit: string): string {
  return fit === 'untriaged' ? 'Untriaged' : (FIT_LABELS[fit as keyof typeof FIT_LABELS] ?? fit)
}

function FitChips({ value, onChange }: { readonly value: string; readonly onChange: (value: string) => void }) {
  const chip = (fit: string, label: string) => (
    <button
      key={fit || 'all'}
      type="button"
      aria-pressed={value === fit}
      onClick={() => onChange(fit)}
      className={cn(
        'rounded-full border px-3 py-1 text-xs font-medium',
        value === fit ? 'border-brand bg-brand text-white' : 'border-paper-line bg-paper text-ink-muted hover:text-ink',
      )}
    >
      {label}
    </button>
  )
  return (
    <div role="group" aria-label="Fit" className="flex flex-wrap gap-1">
      {chip('', 'All')}
      {FIT_FILTERS.map((fit) => chip(fit, chipLabel(fit)))}
    </div>
  )
}

function SearchBox({ value, onSearch }: { readonly value: string; readonly onSearch: (q: string) => void }) {
  const [text, setText] = useState(value)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    onSearch(text.trim())
  }
  return (
    <form role="search" aria-label="Search deals" onSubmit={submit} className="flex items-center gap-2">
      <Input
        aria-label="Search by company or domain"
        placeholder="Company or domain"
        maxLength={100}
        value={text}
        onChange={(event) => setText(event.target.value)}
        className="w-64"
      />
      <Button type="submit" variant="secondary" size="sm">
        Search
      </Button>
    </form>
  )
}

export function PipelineFilters({ filters, onChange }: PipelineFiltersProps) {
  return (
    <div className="flex flex-wrap items-center gap-4">
      <FitChips value={filters.fit} onChange={(value) => onChange('fit', value)} />
      <Select aria-label="Stage" value={filters.stage} onChange={(event) => onChange('stage', event.target.value)} className="w-44">
        <option value="">All stages</option>
        {STAGES.map((stage) => (
          <option key={stage} value={stage}>
            {STAGE_LABELS[stage]}
          </option>
        ))}
      </Select>
      <SearchBox key={filters.q} value={filters.q} onSearch={(q) => onChange('q', q)} />
    </div>
  )
}
