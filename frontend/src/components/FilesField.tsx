import { useRef } from 'react'

import { formatMegabytes } from '@/lib/format'

import { FormField } from './FormField'
import { Button } from './ui/button'

interface FilesFieldProps {
  readonly id: string
  readonly label: string
  /** Extensions for the file picker, such as `['.pdf']`. */
  readonly accept: readonly string[]
  readonly files: readonly File[]
  readonly onChange: (files: readonly File[]) => void
  readonly error?: string
  readonly hint?: string
  readonly disabled?: boolean
}

/** A labelled picker for one or more files. Picking again adds to the list; each can be removed. */
export function FilesField({ id, label, accept, files, onChange, error, hint, disabled }: FilesFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  return (
    <FormField id={id} label={label} error={error} hint={hint}>
      <input
        ref={inputRef}
        id={id}
        type="file"
        multiple
        tabIndex={-1}
        className="sr-only"
        accept={accept.join(',')}
        disabled={disabled}
        aria-invalid={Boolean(error)}
        aria-describedby={error || hint ? `${id}-msg` : undefined}
        onChange={(event) => {
          onChange([...files, ...Array.from(event.target.files ?? [])])
          // Let the same file be picked again after it was removed.
          event.target.value = ''
        }}
      />
      <Button variant="secondary" size="sm" disabled={disabled} onClick={() => inputRef.current?.click()}>
        {files.length > 0 ? 'Add more files' : 'Choose files'}
      </Button>
      {files.length > 0 ? (
        <ul className="mt-2 space-y-1" aria-label="Chosen files">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`} className="flex items-center gap-2 text-sm">
              <span className="min-w-0 flex-1 truncate font-medium">{file.name}</span>
              <span className="text-ink-muted">{formatMegabytes(file.size)}</span>
              <Button variant="link" size="sm" disabled={disabled} onClick={() => onChange(files.filter((_, i) => i !== index))} aria-label={`Remove ${file.name}`}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm text-ink-muted">No files chosen</p>
      )}
    </FormField>
  )
}
