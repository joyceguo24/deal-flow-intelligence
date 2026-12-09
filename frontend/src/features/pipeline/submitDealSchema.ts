import '@/lib/zodConfig'

import { z } from 'zod'

import { ACCEPTED_EXTENSIONS, DOCUMENT_KINDS } from '../deal/labels'

const DOMAIN_MAX = 300
const NAME_MAX = 200
/** A bare domain, optionally typed as a URL; the server canonicalises it. */
const DOMAIN_PATTERN = /^(https?:\/\/)?(www\.)?[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,}(\/\S*)?$/i

function hasAcceptedExtension(file: File): boolean {
  const name = file.name.toLowerCase()
  return ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))
}

export const filesSchema = z
  .array(z.instanceof(File))
  .min(1, 'Choose at least one file.')
  .refine((files) => files.every(hasAcceptedExtension), `Only these file types are accepted: ${ACCEPTED_EXTENSIONS.join(', ')}.`)

export const documentKindSchema = z.enum(DOCUMENT_KINDS as [string, ...string[]], 'Choose a document kind.')

export const submitDealSchema = z.object({
  companyDomain: z
    .string()
    .trim()
    .min(1, 'Enter the company domain.')
    .max(DOMAIN_MAX, 'That domain is too long.')
    .regex(DOMAIN_PATTERN, 'Enter a domain such as example.com.'),
  companyName: z
    .string()
    .trim()
    .max(NAME_MAX, 'That name is too long.')
    .transform((value) => value || undefined),
  kind: documentKindSchema,
  files: filesSchema,
})

export const addDocumentsSchema = z.object({ kind: documentKindSchema, files: filesSchema })

export type SubmitDealForm = z.input<typeof submitDealSchema>
