import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  AUDIT_PAGE_SIZE,
  createUser,
  getSettings,
  getUsage,
  listAudit,
  listTemplates,
  listThesis,
  listUsers,
  publishTemplate,
  publishThesis,
  updateSettings,
  updateUser,
} from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import type { FirmSettingsInput, TemplateSection, ThesisCriteria, UserCreateInput, UserUpdateInput } from '@/api/types'

export function useSettings() {
  return useQuery({ queryKey: queryKeys.adminSettings, queryFn: ({ signal }) => getSettings(signal) })
}

export function useUpdateSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: Partial<FirmSettingsInput>) => updateSettings(input),
    onSuccess: (settings) => queryClient.setQueryData(queryKeys.adminSettings, settings),
  })
}

export function useThesisVersions() {
  return useQuery({ queryKey: queryKeys.thesis, queryFn: ({ signal }) => listThesis(signal) })
}

export function usePublishThesis() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (criteria: ThesisCriteria) => publishThesis(criteria),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.thesis }),
  })
}

export function useTemplateVersions() {
  return useQuery({ queryKey: queryKeys.template, queryFn: ({ signal }) => listTemplates(signal) })
}

export function usePublishTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (sections: readonly TemplateSection[]) => publishTemplate(sections),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.template }),
  })
}

export function useUsers() {
  return useQuery({ queryKey: queryKeys.users, queryFn: ({ signal }) => listUsers(signal) })
}

export function useCreateUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: UserCreateInput) => createUser(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.users }),
  })
}

export function useUpdateUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, input }: { readonly userId: string; readonly input: UserUpdateInput }) => updateUser(userId, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.users }),
  })
}

export function useUsage() {
  return useQuery({ queryKey: queryKeys.usage, queryFn: ({ signal }) => getUsage(signal) })
}

export function useAudit() {
  return useInfiniteQuery({
    queryKey: queryKeys.audit,
    queryFn: ({ pageParam, signal }) => listAudit(pageParam, signal),
    initialPageParam: null as number | null,
    // "Older" asks for entries before the last id shown; a short page means the end.
    getNextPageParam: (last) => (last.length === AUDIT_PAGE_SIZE ? (last[last.length - 1]?.id ?? undefined) : undefined),
  })
}
