import { useSearchParams } from 'react-router'

import { Page } from '@/components/Page'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

import { AuditTab } from './AuditTab'
import { SettingsTab } from './SettingsTab'
import { TemplateTab } from './TemplateTab'
import { ThesisTab } from './ThesisTab'
import { UsageTab } from './UsageTab'
import { UsersTab } from './UsersTab'

const TABS = [
  { value: 'settings', label: 'Settings', Component: SettingsTab },
  { value: 'thesis', label: 'Thesis', Component: ThesisTab },
  { value: 'template', label: 'Memo template', Component: TemplateTab },
  { value: 'users', label: 'Users', Component: UsersTab },
  { value: 'usage', label: 'Usage', Component: UsageTab },
  { value: 'audit', label: 'Audit log', Component: AuditTab },
] as const

export function AdminPage() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.find((item) => item.value === params.get('tab'))?.value ?? 'settings'
  return (
    <Page title="Admin">
      <Tabs value={tab} onValueChange={(next) => setParams({ tab: next }, { replace: true })}>
        <TabsList aria-label="Admin sections">
          {TABS.map((item) => (
            <TabsTrigger key={item.value} value={item.value}>
              {item.label}
            </TabsTrigger>
          ))}
        </TabsList>
        {TABS.map(({ value, Component }) => (
          <TabsContent key={value} value={value}>
            <Component />
          </TabsContent>
        ))}
      </Tabs>
    </Page>
  )
}
