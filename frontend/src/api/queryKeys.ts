/** Query keys in one place so that invalidation stays consistent. */
export const queryKeys = {
  me: ['me'] as const,
  /** Every page of the pipeline, whatever the filters (not the deal details). */
  dealLists: ['deals', 'list'] as const,
  dealList: (filters: Readonly<Record<string, string>>) => ['deals', 'list', filters] as const,
  deal: (dealId: string) => ['deals', 'detail', dealId] as const,
  memos: (dealId: string) => ['memo', dealId] as const,
  memo: (dealId: string, kind: 'triage' | 'deep') => ['memo', dealId, kind] as const,
  allMemos: ['memo'] as const,
  source: (sourceId: string) => ['sources', sourceId] as const,
  conversations: (dealId: string) => ['conversations', 'deal', dealId] as const,
  conversation: (conversationId: string) => ['conversations', 'detail', conversationId] as const,
  adminSettings: ['admin', 'settings'] as const,
  thesis: ['admin', 'thesis'] as const,
  template: ['admin', 'template'] as const,
  users: ['admin', 'users'] as const,
  usage: ['admin', 'usage'] as const,
  audit: ['admin', 'audit'] as const,
}
