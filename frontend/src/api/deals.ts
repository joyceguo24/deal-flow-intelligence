import { API_BASE, request } from './client'
import type {
  Deal,
  DealPage,
  DealUpdateInput,
  DocumentKind,
  FitFilter,
  Memo,
  RunCreated,
  SubmitResult,
} from './types'

export interface DealFilters {
  readonly fit?: FitFilter | ''
  readonly stage?: string
  readonly q?: string
}

export const PAGE_SIZE = 50

export function listDeals(filters: DealFilters, cursor: string | null, signal?: AbortSignal): Promise<DealPage> {
  return request<DealPage>('/deals', {
    query: { fit: filters.fit, stage: filters.stage, q: filters.q?.trim(), cursor, limit: PAGE_SIZE },
    signal,
  })
}

export function getDeal(dealId: string, signal?: AbortSignal): Promise<Deal> {
  return request<Deal>(`/deals/${encodeURIComponent(dealId)}`, { signal })
}

export function updateDeal(dealId: string, input: DealUpdateInput): Promise<Deal> {
  return request<Deal>(`/deals/${encodeURIComponent(dealId)}`, { method: 'PATCH', json: input })
}

export interface SubmitDealInput {
  readonly companyDomain: string
  readonly companyName?: string
  readonly kind: DocumentKind
  readonly files: readonly File[]
}

function filesForm(files: readonly File[], kind: DocumentKind): FormData {
  const form = new FormData()
  form.append('kind', kind)
  files.forEach((file) => form.append('files', file, file.name))
  return form
}

/** Multipart POST /deals. The key makes a retried submission (double click, flaky network) safe. */
export function submitDeal(input: SubmitDealInput, idempotencyKey: string): Promise<SubmitResult> {
  const form = filesForm(input.files, input.kind)
  form.append('company_domain', input.companyDomain)
  if (input.companyName) form.append('company_name', input.companyName)
  return request<SubmitResult>('/deals', { method: 'POST', form, headers: { 'Idempotency-Key': idempotencyKey } })
}

export function addDocuments(dealId: string, files: readonly File[], kind: DocumentKind): Promise<SubmitResult> {
  return request<SubmitResult>(`/deals/${encodeURIComponent(dealId)}/documents`, {
    method: 'POST',
    form: filesForm(files, kind),
  })
}

export function startRun(dealId: string, tier: 'triage' | 'deep'): Promise<RunCreated> {
  return request<RunCreated>(`/deals/${encodeURIComponent(dealId)}/runs`, { method: 'POST', json: { tier } })
}

export function cancelRun(runId: string): Promise<unknown> {
  return request<unknown>(`/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST' })
}

export function getMemo(dealId: string, kind: 'triage' | 'deep', signal?: AbortSignal): Promise<Memo> {
  return request<Memo>(`/deals/${encodeURIComponent(dealId)}/memo`, { query: { kind }, signal })
}

/** A plain link: GET carries the session cookie, and the server sends it as an attachment. */
export function documentFileUrl(documentId: string): string {
  return `${API_BASE}/documents/${encodeURIComponent(documentId)}/file`
}
