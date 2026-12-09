import { lookup } from './lookup'

/** UI gating only. The server enforces every permission. */

export const ROLES = ['analyst', 'associate', 'partner', 'admin'] as const
export type Role = (typeof ROLES)[number]

export const ROLE_LABELS: Readonly<Record<Role, string>> = {
  analyst: 'Analyst',
  associate: 'Associate',
  partner: 'Partner',
  admin: 'Admin',
}

export function roleLabel(role: string): string {
  return lookup<string>(ROLE_LABELS, role) ?? role
}

export function isAdmin(role: string | undefined): boolean {
  return role === 'admin'
}
