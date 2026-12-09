/**
 * Look up a server-supplied string in a table of known values. Unlike `table[key]`, this never
 * returns something inherited from Object.prototype (such as "constructor" or "toString").
 */
export function lookup<T>(table: Readonly<Record<string, T>>, key: string): T | undefined {
  return Object.hasOwn(table, key) ? table[key] : undefined
}
