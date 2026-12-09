import { z } from 'zod'

/**
 * Zod normally probes for `new Function` (when an object schema is constructed) so that it
 * can compile fast parsers. Under this app's Content-Security-Policy (default-src 'self', no
 * 'unsafe-eval') the probe is blocked and reported as a violation, so turn that path off.
 *
 * Import this module before constructing any schema: it is the first import in main.tsx,
 * and every schema file imports it too.
 */
z.config({ jitless: true })
