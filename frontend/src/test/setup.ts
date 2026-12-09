import '@testing-library/jest-dom/vitest'

import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

// jsdom has no layout engine; these are the browser APIs the UI libraries expect to exist.
Object.defineProperty(globalThis, 'ResizeObserver', { value: ResizeObserverStub, writable: true })
Object.defineProperty(Element.prototype, 'scrollTo', { value: () => {}, writable: true })
Object.defineProperty(Element.prototype, 'scrollIntoView', { value: () => {}, writable: true })
Object.defineProperty(Element.prototype, 'hasPointerCapture', { value: () => false, writable: true })

// Screens chain several requests and load lazily; the 1 s default is too tight under a full, parallel run.
configure({ asyncUtilTimeout: 8000 })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})
