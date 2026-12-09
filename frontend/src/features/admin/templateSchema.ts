import '@/lib/zodConfig'

import { z } from 'zod'

export const SECTIONS_MIN = 1
export const SECTIONS_MAX = 15
const SECTION_KEY = /^[a-z][a-z0-9_]{1,39}$/

const sectionSchema = z.object({
  key: z.string().trim().regex(SECTION_KEY, 'Use lower_snake_case: 2 to 40 characters, starting with a letter.'),
  title: z.string().trim().min(1, 'Enter a title.').max(80, 'Keep the title under 80 characters.'),
  guidance: z.string().trim().min(1, 'Say what this section covers.').max(600, 'Keep the guidance under 600 characters.'),
})

export const templateSchema = z.object({
  sections: z
    .array(sectionSchema)
    .min(SECTIONS_MIN, 'Add at least one section.')
    .max(SECTIONS_MAX, `At most ${SECTIONS_MAX} sections.`)
    .superRefine((sections, context) => {
      sections.forEach((section, index) => {
        if (sections.findIndex((other) => other.key.trim() === section.key.trim()) !== index) {
          context.addIssue({ code: 'custom', path: [index, 'key'], message: 'Each key must be unique.' })
        }
      })
    }),
})

/** A section being edited; `id` is local, so React keeps focus while sections move. */
export interface DraftSection {
  readonly id: string
  readonly key: string
  readonly title: string
  readonly guidance: string
}

let nextId = 0
export function newDraftId(): string {
  nextId += 1
  return `section-${nextId}`
}

function str(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

export function toDraftSections(sections: readonly Readonly<Record<string, unknown>>[] | undefined): DraftSection[] {
  return (sections ?? []).map((section) => ({ id: newDraftId(), key: str(section.key), title: str(section.title), guidance: str(section.guidance) }))
}

export function moveItem<T>(items: readonly T[], from: number, to: number): T[] {
  if (to < 0 || to >= items.length || from === to) return [...items]
  const moved = items[from]
  if (moved === undefined) return [...items]
  const without = items.filter((_, index) => index !== from)
  return [...without.slice(0, to), moved, ...without.slice(to)]
}
