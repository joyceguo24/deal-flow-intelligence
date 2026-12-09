import '@/lib/zodConfig'

import { z } from 'zod'

export const QUESTION_MAX = 2000

export const questionSchema = z.object({
  content: z.string().trim().min(1, 'Type a question.').max(QUESTION_MAX, `Keep the question under ${QUESTION_MAX} characters.`),
})
