import { useState, type FormEvent } from 'react'

import { InlineError } from '@/components/PageStates'
import { SelectField } from '@/components/SelectField'
import { TextField } from '@/components/TextField'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { ROLE_LABELS, ROLES } from '@/lib/roles'
import { validate, type FieldErrors } from '@/lib/validation'

import { useCreateUser } from './useAdmin'
import { userSchema } from './userSchema'

const ROLE_OPTIONS = ROLES.map((role) => ({ value: role, label: ROLE_LABELS[role] }))
const EMPTY = { email: '', name: '', role: 'analyst', password: '' }

function AddUserForm({ onDone }: { readonly onDone: () => void }) {
  const [form, setForm] = useState(EMPTY)
  const [errors, setErrors] = useState<FieldErrors>({})
  const create = useCreateUser()
  const set = (patch: Partial<typeof EMPTY>) => setForm((current) => ({ ...current, ...patch }))
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(userSchema, form)
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) create.mutate(result.data, { onSuccess: onDone })
  }
  return (
    <form onSubmit={onSubmit} noValidate aria-label="Add user" className="space-y-4">
      <TextField id="user-email" label="Email" type="email" value={form.email} onChange={(email) => set({ email })} error={errors.email} />
      <TextField id="user-name" label="Name" value={form.name} onChange={(name) => set({ name })} error={errors.name} />
      <SelectField id="user-role" label="Role" value={form.role} options={ROLE_OPTIONS} onChange={(role) => set({ role })} error={errors.role} />
      <TextField id="user-password" label="Initial password" type="password" autoComplete="new-password" value={form.password} onChange={(password) => set({ password })} error={errors.password} hint="At least 12 characters. Share it with the person securely." />
      <InlineError error={create.error} />
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onDone} disabled={create.isPending}>
          Cancel
        </Button>
        <Button type="submit" disabled={create.isPending}>
          {create.isPending ? 'Adding…' : 'Add user'}
        </Button>
      </div>
    </form>
  )
}

export function AddUserDialog() {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button onClick={() => setOpen(true)}>Add user</Button>
      {open ? (
        <DialogContent title="Add a user" description="They can sign in with this email and password.">
          <AddUserForm onDone={() => setOpen(false)} />
        </DialogContent>
      ) : null}
    </Dialog>
  )
}
