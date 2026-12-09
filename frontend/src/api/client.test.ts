import { apiError, mockApi, reply } from '@/test/mockApi'

import { buildUrl, request } from './client'
import { submitDeal } from './deals'
import { ApiError, errorMessage, isUnauthenticated, networkError, toApiError } from './errors'

describe('buildUrl', () => {
  it('prefixes the versioned API base path', () => {
    expect(buildUrl('/me')).toBe('/api/v1/me')
  })

  it('adds query parameters and skips empty ones', () => {
    const url = buildUrl('/deals', { limit: 50, cursor: null, stage: '', fit: 'pass', other: undefined, flag: true })
    expect(url).toBe('/api/v1/deals?limit=50&fit=pass&flag=true')
  })

  it('repeats array parameters and encodes values', () => {
    expect(buildUrl('/x', { tag: ['a', 'b'], q: 'a b&c=d' })).toBe('/api/v1/x?tag=a&tag=b&q=a+b%26c%3Dd')
  })
})

describe('request', () => {
  it('sends the CSRF header and same-origin credentials on a GET', async () => {
    const api = mockApi({ 'GET /me': { ok: true } })
    await expect(request('/me')).resolves.toEqual({ ok: true })
    const call = api.calls[0]
    expect(call?.method).toBe('GET')
    expect(call?.headers['X-Requested-With']).toBe('vci')
    expect(call?.credentials).toBe('same-origin')
    expect(call?.headers['Content-Type']).toBeUndefined()
  })

  it.each(['POST', 'PUT', 'PATCH', 'DELETE'] as const)('sends the CSRF header on every %s', async (method) => {
    const api = mockApi({ [`${method} /thing`]: reply(200, {}) })
    await request('/thing', { method, json: { a: 1 } })
    expect(api.calls[0]?.headers['X-Requested-With']).toBe('vci')
    expect(api.calls[0]?.headers['Content-Type']).toBe('application/json')
    expect(api.calls[0]?.json).toEqual({ a: 1 })
  })

  it('sends multipart bodies without a content type, plus extra headers', async () => {
    const api = mockApi({ 'POST /deals': reply(202, { deal_id: 'd1' }) })
    const file = new File(['%PDF'], 'deck.pdf', { type: 'application/pdf' })
    await submitDeal({ companyDomain: 'acme.example', companyName: 'Acme', kind: 'deck', files: [file] }, 'key-123')
    const call = api.calls[0]
    expect(call?.headers['Content-Type']).toBeUndefined()
    expect(call?.headers['Idempotency-Key']).toBe('key-123')
    expect(call?.headers['X-Requested-With']).toBe('vci')
    expect(call?.form?.get('company_domain')).toBe('acme.example')
    expect(call?.form?.get('company_name')).toBe('Acme')
    expect(call?.form?.get('kind')).toBe('deck')
    expect((call?.form?.getAll('files')[0] as File).name).toBe('deck.pdf')
  })

  it('returns undefined for 204 No Content', async () => {
    mockApi({ 'POST /auth/logout': reply(204) })
    await expect(request('/auth/logout', { method: 'POST' })).resolves.toBeUndefined()
  })

  it('returns undefined for an empty or non-JSON success body', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('not json', { status: 200 })))
    await expect(request('/thing')).resolves.toBeUndefined()
  })

  it.each([400, 401, 403, 404, 409, 413, 422, 429])('throws ApiError with status %i and the error shape', async (status) => {
    mockApi({ 'GET /thing': apiError(status, 'A readable message.', 'some_code', { field: 'name' }) })
    const error = await request('/thing').catch((caught: unknown) => caught)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status, code: 'some_code', message: 'A readable message.', details: { field: 'name' } })
  })

  it('reads the 403 of a request that the CSRF guard refused', async () => {
    mockApi({ 'POST /deals/d1/runs': apiError(403, 'Missing X-Requested-With header.', 'forbidden') })
    const error = await request('/deals/d1/runs', { method: 'POST', json: { tier: 'deep' } }).catch((caught: unknown) => caught)
    expect(errorMessage(error)).toBe('Missing X-Requested-With header.')
  })

  it('falls back to a generic message when the error body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>Bad gateway</html>', { status: 502 })))
    const error = await request('/thing').catch((caught: unknown) => caught)
    expect(error).toMatchObject({ status: 502, code: 'error', message: 'The server is not available right now (502). Try again in a moment.' })
  })

  it('explains a 413 that came from the proxy', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>413</html>', { status: 413 })))
    const error = await request('/thing', { method: 'POST' }).catch((caught: unknown) => caught)
    expect(error).toMatchObject({ status: 413, message: 'That upload is too large.' })
  })

  it('turns a network failure into an ApiError with a readable message', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    const error = await request('/thing').catch((caught: unknown) => caught)
    expect(error).toMatchObject({ status: 0, code: 'network_error' })
    expect(errorMessage(error)).toMatch(/Could not reach the server/)
  })

  it('lets an aborted request reject as an abort', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new DOMException('Aborted', 'AbortError'))))
    const error = await request('/thing').catch((caught: unknown) => caught)
    expect(error).not.toBeInstanceOf(ApiError)
    expect((error as DOMException).name).toBe('AbortError')
  })
})

describe('toApiError', () => {
  it('reads the documented error shape', () => {
    const error = toApiError(409, { error: { code: 'conflict', message: 'Already ended.', details: { status: 'failed' } } })
    expect(error).toMatchObject({ name: 'ApiError', status: 409, code: 'conflict', message: 'Already ended.', details: { status: 'failed' } })
  })

  it.each([undefined, null, 'text', [], {}, { error: 'nope' }, { error: { code: 5, message: '' } }])('tolerates an unexpected body: %j', (body) => {
    const error = toApiError(500, body)
    expect(error).toMatchObject({ status: 500, code: 'error', message: 'The server returned an error (500).', details: {} })
  })
})

describe('errorMessage', () => {
  it('appends field messages from a validation error', () => {
    const error = new ApiError(422, 'invalid', 'The request is not valid.', {
      fields: [{ field: 'body.name', message: 'Too short' }, { message: 'Bad value' }, 'junk'],
    })
    expect(errorMessage(error)).toBe('The request is not valid. body.name: Too short; Bad value')
  })

  it('never shows the text of an unknown error', () => {
    expect(errorMessage(new Error('secret stack detail'))).toBe('Something went wrong. Try again.')
  })

  it('recognises a 401 only', () => {
    expect(isUnauthenticated(new ApiError(401, 'unauthenticated', 'Sign in.'))).toBe(true)
    expect(isUnauthenticated(networkError())).toBe(false)
  })
})
