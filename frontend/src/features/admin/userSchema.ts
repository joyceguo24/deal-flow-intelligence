import '@/lib/zodConfig'

import { z } from 'zod'

import { ROLES } from '@/lib/roles'

import { EMAIL_PATTERN } from '../auth/loginSchema'

export const userSchema = z.object({
  email: z.string().trim().max(320, 'That email is too long.').regex(EMAIL_PATTERN, 'Enter a valid email address.'),
  name: z.string().trim().min(1, 'Enter a name.').max(120, 'Keep the name under 120 characters.'),
  role: z.enum(ROLES, 'Choose a role.'),
  password: z.string().min(12, 'Use at least 12 characters.').max(200, 'That password is too long.'),
})
