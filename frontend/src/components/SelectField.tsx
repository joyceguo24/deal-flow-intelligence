import { FormField } from './FormField'
import { Select } from './ui/input'

export interface SelectOption {
  readonly value: string
  readonly label: string
}

interface SelectFieldProps {
  readonly id: string
  readonly label: string
  readonly value: string
  readonly options: readonly SelectOption[]
  readonly onChange: (value: string) => void
  /** Shown as a first, empty option: "nothing chosen yet". */
  readonly placeholder?: string
  readonly error?: string
  readonly hint?: string
  readonly disabled?: boolean
}

/** A labelled select with its validation message wired up for assistive technology. */
export function SelectField({ id, label, value, options, onChange, placeholder, error, hint, disabled }: SelectFieldProps) {
  return (
    <FormField id={id} label={label} error={error} hint={hint}>
      <Select
        id={id}
        value={value}
        disabled={disabled}
        aria-invalid={Boolean(error)}
        aria-describedby={error || hint ? `${id}-msg` : undefined}
        onChange={(event) => onChange(event.target.value)}
      >
        {placeholder ? <option value="">{placeholder}</option> : null}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </Select>
    </FormField>
  )
}
