import { useId, type ReactNode } from 'react'

interface TooltipProps {
  readonly text: string
  readonly children: ReactNode
}

/**
 * A plain-language explanation that appears on hover and on keyboard focus. The trigger is
 * focusable and points at the text with aria-describedby, so screen readers announce it too.
 */
export function Tooltip({ text, children }: TooltipProps) {
  const id = useId()
  return (
    <span className="group relative inline-flex">
      <span tabIndex={0} aria-describedby={id} className="inline-flex rounded focus-visible:outline-2">
        {children}
      </span>
      <span
        id={id}
        role="tooltip"
        className="pointer-events-none absolute bottom-full left-0 z-30 mb-1 hidden w-max max-w-64 rounded bg-ink px-2 py-1 text-xs font-normal text-white shadow group-focus-within:block group-hover:block"
      >
        {text}
      </span>
    </span>
  )
}
