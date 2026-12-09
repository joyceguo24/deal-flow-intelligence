import * as DialogPrimitive from '@radix-ui/react-dialog'
import type { ReactNode } from 'react'

import { cn } from '@/lib/cn'

export const Dialog = DialogPrimitive.Root
export const DialogTrigger = DialogPrimitive.Trigger
export const DialogClose = DialogPrimitive.Close

interface DialogContentProps {
  readonly title: string
  readonly description: string
  readonly children: ReactNode
  readonly className?: string
  /** "center" is a modal dialog; "side" is a full-height panel on the right. */
  readonly placement?: 'center' | 'side'
}

const PLACEMENT = {
  center: 'left-1/2 top-1/2 max-h-[85vh] w-[480px] -translate-x-1/2 -translate-y-1/2 rounded-lg',
  side: 'bottom-0 right-0 top-0 flex w-[min(720px,100vw)] flex-col',
} as const

export function DialogContent({ title, description, children, className, placement = 'center' }: DialogContentProps) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-black/40" />
      <DialogPrimitive.Content
        className={cn('fixed z-50 overflow-y-auto border border-paper-line bg-paper p-6 shadow-lg', PLACEMENT[placement], className)}
      >
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <DialogPrimitive.Title className="text-base font-semibold">{title}</DialogPrimitive.Title>
            <DialogPrimitive.Description className="mt-1 text-sm text-ink-muted">{description}</DialogPrimitive.Description>
          </div>
          <DialogPrimitive.Close className="rounded px-2 py-1 text-sm text-ink-muted hover:bg-paper-sunk hover:text-ink" aria-label="Close">
            ✕
          </DialogPrimitive.Close>
        </div>
        <div className={cn('mt-4', placement === 'side' && 'flex min-h-0 flex-1 flex-col')}>{children}</div>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  )
}
