import { FormField } from './FormField'
import { Input, Textarea } from './ui/input'

interface TextFieldProps {
  readonly id: string
  readonly label: string
  readonly value: string
  readonly onChange: (value: string) => void
  readonly error?: string
  readonly hint?: string
  readonly type?: 'text' | 'email' | 'password'
  readonly autoComplete?: string
  readonly disabled?: boolean
  readonly multiline?: boolean
}

/** A labelled text input with its validation message wired up for assistive technology. */
export function TextField({ id, label, value, onChange, error, hint, type = 'text', autoComplete = 'off', disabled, multiline }: TextFieldProps) {
  const shared = {
    id,
    value,
    disabled,
    'aria-invalid': Boolean(error),
    'aria-describedby': error || hint ? `${id}-msg` : undefined,
  }
  return (
    <FormField id={id} label={label} error={error} hint={hint}>
      {multiline ? (
        <Textarea {...shared} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <Input {...shared} type={type} autoComplete={autoComplete} onChange={(event) => onChange(event.target.value)} />
      )}
    </FormField>
  )
}
