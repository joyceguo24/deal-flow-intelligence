const DEFAULT_PATH = '/'
const LOGIN_PATH = '/login'
const ALLOWED_PROTOCOLS: ReadonlySet<string> = new Set(['http:', 'https:'])
/** Only used to resolve relative paths; its value never reaches the result. */
const PLACEHOLDER_ORIGIN = 'http://same-origin.invalid'
// Browsers strip tabs and newlines from URLs, so "/\t/evil.example" would become "//evil.example".
// eslint-disable-next-line no-control-regex
const UNSAFE_CHARACTERS = /[\u0000-\u001f\u007f\\]/

/**
 * The post-login destination. Only same-origin absolute paths are accepted, so a crafted
 * `?next=` cannot send the user to another site. Returns the normalised path.
 */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || UNSAFE_CHARACTERS.test(next) || !next.startsWith('/') || next.startsWith('//')) return DEFAULT_PATH
  try {
    const url = new URL(next, PLACEHOLDER_ORIGIN)
    if (url.origin !== PLACEHOLDER_ORIGIN || url.pathname === LOGIN_PATH) return DEFAULT_PATH
    return `${url.pathname}${url.search}${url.hash}`
  } catch {
    return DEFAULT_PATH
  }
}

export function loginPathFor(currentPath: string): string {
  const next = safeNextPath(currentPath)
  return next === DEFAULT_PATH ? LOGIN_PATH : `${LOGIN_PATH}?next=${encodeURIComponent(next)}`
}

/** External links are limited to http and https. */
export function safeExternalUrl(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    const parsed = new URL(url)
    return ALLOWED_PROTOCOLS.has(parsed.protocol) ? parsed.toString() : null
  } catch {
    return null
  }
}
