import { request } from './client'
import type {
  AuditEntry,
  FirmSettings,
  FirmSettingsInput,
  Template,
  TemplateSection,
  Thesis,
  ThesisCriteria,
  Usage,
  User,
  UserCreateInput,
  UserUpdateInput,
} from './types'

export function getSettings(signal?: AbortSignal): Promise<FirmSettings> {
  return request<FirmSettings>('/admin/settings', { signal })
}

export function updateSettings(input: Partial<FirmSettingsInput>): Promise<FirmSettings> {
  return request<FirmSettings>('/admin/settings', { method: 'PATCH', json: input })
}

export function listThesis(signal?: AbortSignal): Promise<Thesis[]> {
  return request<Thesis[]>('/admin/thesis', { signal })
}

export function publishThesis(criteria: ThesisCriteria): Promise<Thesis> {
  return request<Thesis>('/admin/thesis', { method: 'POST', json: { criteria } })
}

export function listTemplates(signal?: AbortSignal): Promise<Template[]> {
  return request<Template[]>('/admin/template', { signal })
}

export function publishTemplate(sections: readonly TemplateSection[]): Promise<Template> {
  return request<Template>('/admin/template', { method: 'POST', json: { template: { sections } } })
}

export function listUsers(signal?: AbortSignal): Promise<User[]> {
  return request<User[]>('/admin/users', { signal })
}

export function createUser(input: UserCreateInput): Promise<User> {
  return request<User>('/admin/users', { method: 'POST', json: input })
}

export function updateUser(userId: string, input: UserUpdateInput): Promise<User> {
  return request<User>(`/admin/users/${encodeURIComponent(userId)}`, { method: 'PATCH', json: input })
}

export function getUsage(signal?: AbortSignal): Promise<Usage> {
  return request<Usage>('/admin/usage', { signal })
}

export const AUDIT_PAGE_SIZE = 50

export function listAudit(before: number | null, signal?: AbortSignal): Promise<AuditEntry[]> {
  return request<AuditEntry[]>('/admin/audit', { query: { before, limit: AUDIT_PAGE_SIZE }, signal })
}
