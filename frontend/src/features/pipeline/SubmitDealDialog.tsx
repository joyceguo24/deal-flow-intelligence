import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'

import { submitDeal, type SubmitDealInput } from '@/api/deals'
import { queryKeys } from '@/api/queryKeys'
import type { DocumentKind } from '@/api/types'
import { FilesField } from '@/components/FilesField'
import { InlineError } from '@/components/PageStates'
import { SelectField } from '@/components/SelectField'
import { TextField } from '@/components/TextField'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { validate, type FieldErrors } from '@/lib/validation'

import { ACCEPTED_EXTENSIONS, DOCUMENT_KIND_LABELS, DOCUMENT_KINDS } from '../deal/labels'
import { submitDealSchema } from './submitDealSchema'

const KIND_OPTIONS = DOCUMENT_KINDS.map((kind) => ({ value: kind, label: DOCUMENT_KIND_LABELS[kind] }))

function useSubmitDeal(idempotencyKey: string) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: (input: SubmitDealInput) => submitDeal(input, idempotencyKey),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.dealLists })
      navigate(`/deals/${result.deal_id}`)
    },
  })
}

function SubmitDealForm({ idempotencyKey, onCancel }: { readonly idempotencyKey: string; readonly onCancel: () => void }) {
  const [domain, setDomain] = useState('')
  const [name, setName] = useState('')
  const [kind, setKind] = useState<string>('deck')
  const [files, setFiles] = useState<readonly File[]>([])
  const [errors, setErrors] = useState<FieldErrors>({})
  const submit = useSubmitDeal(idempotencyKey)

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(submitDealSchema, { companyDomain: domain, companyName: name, kind, files: [...files] })
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) submit.mutate({ ...result.data, kind: result.data.kind as DocumentKind })
  }

  return (
    <form onSubmit={onSubmit} noValidate aria-label="Submit deal" className="space-y-4">
      <TextField id="deal-domain" label="Company domain" value={domain} onChange={setDomain} error={errors.companyDomain} hint="For example acme.com" />
      <TextField id="deal-name" label="Company name (optional)" value={name} onChange={setName} error={errors.companyName} />
      <SelectField id="deal-kind" label="Document kind" value={kind} options={KIND_OPTIONS} onChange={setKind} error={errors.kind} />
      <FilesField
        id="deal-files"
        label="Files"
        accept={ACCEPTED_EXTENSIONS}
        files={files}
        onChange={setFiles}
        error={errors.files}
        hint={`Accepted: ${ACCEPTED_EXTENSIONS.join(', ')}`}
        disabled={submit.isPending}
      />
      <InlineError error={submit.error} />
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onCancel} disabled={submit.isPending}>
          Cancel
        </Button>
        <Button type="submit" disabled={submit.isPending}>
          {submit.isPending ? 'Submitting…' : 'Submit deal'}
        </Button>
      </div>
    </form>
  )
}

/**
 * Each opening of the dialog gets a fresh Idempotency-Key, so a retried submit of the same
 * form (double click, a timeout) never creates a second deal.
 */
export function SubmitDealDialog() {
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null)
  const close = () => setIdempotencyKey(null)
  return (
    <Dialog open={idempotencyKey !== null} onOpenChange={(open) => (open ? setIdempotencyKey(crypto.randomUUID()) : close())}>
      <Button onClick={() => setIdempotencyKey(crypto.randomUUID())}>Submit deal</Button>
      {idempotencyKey ? (
        <DialogContent title="Submit a deal" description="Upload the company's materials. Triage starts as soon as the files are read.">
          <SubmitDealForm key={idempotencyKey} idempotencyKey={idempotencyKey} onCancel={close} />
        </DialogContent>
      ) : null}
    </Dialog>
  )
}
