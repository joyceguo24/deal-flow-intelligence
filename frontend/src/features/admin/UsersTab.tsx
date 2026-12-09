import type { User } from '@/api/types'
import { ErrorState, InlineError, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { Table, Td, Th } from '@/components/ui/table'
import { ROLE_LABELS, ROLES, roleLabel } from '@/lib/roles'

import { useMe } from '../auth/useSession'
import { AddUserDialog } from './AddUserDialog'
import { useUpdateUser, useUsers } from './useAdmin'

function UserRow({ user, isMe }: { readonly user: User; readonly isMe: boolean }) {
  const update = useUpdateUser()
  const known = (ROLES as readonly string[]).includes(user.role)
  return (
    <tr>
      <Td>
        <div className="font-medium">
          {user.name} {isMe ? <span className="text-xs text-ink-muted">(you)</span> : null}
        </div>
        <div className="text-xs text-ink-muted">{user.email}</div>
      </Td>
      <Td>
        <Select
          aria-label={`Role of ${user.name}`}
          className="w-36"
          value={user.role}
          disabled={isMe || update.isPending}
          onChange={(event) => update.mutate({ userId: user.id, input: { role: event.target.value as (typeof ROLES)[number] } })}
        >
          {known ? null : <option value={user.role}>{roleLabel(user.role)}</option>}
          {ROLES.map((role) => (
            <option key={role} value={role}>
              {ROLE_LABELS[role]}
            </option>
          ))}
        </Select>
      </Td>
      <Td>{user.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Deactivated</Badge>}</Td>
      <Td>
        <Button
          size="sm"
          variant={user.is_active ? 'danger' : 'secondary'}
          disabled={isMe || update.isPending}
          onClick={() => update.mutate({ userId: user.id, input: { is_active: !user.is_active } })}
          aria-label={`${user.is_active ? 'Deactivate' : 'Reactivate'} ${user.name}`}
        >
          {user.is_active ? 'Deactivate' : 'Reactivate'}
        </Button>
        <InlineError error={update.error} className="mt-1" />
      </Td>
    </tr>
  )
}

export function UsersTab() {
  const users = useUsers()
  const me = useMe()
  if (users.isPending) return <LoadingState label="Loading users…" />
  if (!users.data) return <ErrorState error={users.error} title="Could not load users." onRetry={() => void users.refetch()} />
  return (
    <Section title="Users" actions={<AddUserDialog />}>
      <Table aria-label="Users">
        <thead>
          <tr>
            <Th>User</Th>
            <Th>Role</Th>
            <Th>Status</Th>
            <Th>Access</Th>
          </tr>
        </thead>
        <tbody>
          {users.data.map((user) => (
            <UserRow key={user.id} user={user} isMe={user.id === me.data?.user.id} />
          ))}
        </tbody>
      </Table>
    </Section>
  )
}
