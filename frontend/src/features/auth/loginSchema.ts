import '@/lib/zodConfig'

import { z } from 'zod'

const EMAIL_MAX = 320
const PASSWORD_MAX = 1024

export const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

export const loginSchema = z.object({
  email: z.string().trim().max(EMAIL_MAX, 'That email is too long.').regex(EMAIL_PATTERN, 'Enter a valid email address.'),
  password: z.string().min(1, 'Enter your password.').max(PASSWORD_MAX, 'That password is too long.'),
})
