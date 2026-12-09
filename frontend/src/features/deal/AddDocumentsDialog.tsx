import { useState, type FormEvent } from 'react'

import type { DocumentKind, SubmitResult } from '@/api/types'
import { FilesField } from '@/components/FilesField'
import { InlineError } from '@/components/PageStates'
import { SelectField } from '@/components/SelectField'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { validate, type FieldErrors } from '@/lib/validation'

import { addDocumentsSchema } from '../pipeline/submitDealSchema'
import { ACCEPTED_EXTENSIONS, DOCUMENT_KIND_LABELS, DOCUMENT_KINDS } from './labels'
import { useAddDocuments } from './useDeal'

const KIND_OPTIONS = DOCUMENT_KINDS.map((kind) => ({ value: kind, label: DOCUMENT_KIND_LABELS[kind] }))

function resultText(result: SubmitResult): string {
  const added = `${result.documents_added} ${result.documents_added === 1 ? 'document' : 'documents'} added`
  const duplicates = result.duplicates > 0 ? `, ${result.duplicates} already on the deal` : ''
  const run = result.run_id ? '. Triage will run again with the new material.' : '.'
  return `${added}${duplicates}${run}`
}

function AddDocumentsForm({ dealId, onDone }: { readonly dealId: string; readonly onDone: () => void }) {
  const [kind, setKind] = useState<string>('data_room')
  const [files, setFiles] = useState<readonly File[]>([])
  const [errors, setErrors] = useState<FieldErrors>({})
  const add = useAddDocuments(dealId)
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(addDocumentsSchema, { kind, files: [...files] })
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) add.mutate({ files: result.data.files, kind: result.data.kind as DocumentKind })
  }
  if (add.data) {
    return (
      <div className="space-y-4">
        <p role="status" className="text-sm">{resultText(add.data)}</p>
        <div className="flex justify-end">
          <Button onClick={onDone}>Done</Button>
        </div>
      </div>
    )
  }
  return (
    <form onSubmit={onSubmit} noValidate aria-label="Add documents" className="space-y-4">
      <SelectField id="doc-kind" label="Document kind" value={kind} options={KIND_OPTIONS} onChange={setKind} error={errors.kind} />
      <FilesField id="doc-files" label="Files" accept={ACCEPTED_EXTENSIONS} files={files} onChange={setFiles} error={errors.files} disabled={add.isPending} />
      <InlineError error={add.error} />
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onDone} disabled={add.isPending}>
          Cancel
        </Button>
        <Button type="submit" disabled={add.isPending}>
          {add.isPending ? 'Uploading…' : 'Upload'}
        </Button>
      </div>
    </form>
  )
}

export function AddDocumentsDialog({ dealId }: { readonly dealId: string }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        Add documents
      </Button>
      {open ? (
        <DialogContent title="Add documents" description="New material is read and the deal is triaged again.">
          <AddDocumentsForm dealId={dealId} onDone={() => setOpen(false)} />
        </DialogContent>
      ) : null}
    </Dialog>
  )
}
