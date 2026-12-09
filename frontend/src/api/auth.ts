import { request } from './client'
import type { LoginInput, Me, User } from './types'

export function login(input: LoginInput): Promise<User> {
  return request<User>('/auth/login', { method: 'POST', json: input })
}

export function logout(): Promise<void> {
  return request<void>('/auth/logout', { method: 'POST' })
}

export function getMe(signal?: AbortSignal): Promise<Me> {
  return request<Me>('/me', { signal })
}
