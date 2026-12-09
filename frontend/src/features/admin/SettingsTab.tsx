import { useState, type FormEvent } from 'react'

import type { FirmSettings } from '@/api/types'
import { CheckboxField } from '@/components/CheckboxField'
import { ErrorState, InlineError, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { TextField } from '@/components/TextField'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { validate, type FieldErrors } from '@/lib/validation'

import { initialSettingsForm, settingsChanges, settingsSchema, type SettingsForm } from './settingsSchema'
import { useSettings, useUpdateSettings } from './useAdmin'

function IntakeAddress({ address }: { readonly address: string }) {
  const [copied, setCopied] = useState<'yes' | 'failed' | null>(null)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(address)
      setCopied('yes')
    } catch {
      setCopied('failed')
    }
  }
  return (
    <div className="space-y-1">
      <p className="text-sm font-medium">Intake email address</p>
      <div className="flex items-center gap-2">
        <code className="rounded border border-paper-line bg-paper-sunk px-2 py-1 text-sm" aria-label="Intake email address">
          {address}
        </code>
        <Button variant="secondary" size="sm" onClick={() => void copy()}>
          Copy
        </Button>
        <span role="status" className="text-xs text-ink-muted">
          {copied === 'yes' ? 'Copied.' : copied === 'failed' ? 'Could not copy. Select the address and copy it by hand.' : ''}
        </span>
      </div>
      <p className="text-xs text-ink-muted">Forward decks to this address and they enter the pipeline.</p>
    </div>
  )
}

function CrmFields({ form, set, errors, settings }: { readonly form: SettingsForm; readonly set: (patch: Partial<SettingsForm>) => void; readonly errors: FieldErrors; readonly settings: FirmSettings }) {
  return (
    <fieldset className="space-y-3 rounded-lg border border-paper-line p-4">
      <legend className="px-1 text-sm font-medium">CRM webhook</legend>
      <TextField id="crm-url" label="Webhook URL" value={form.crmUrl} onChange={(crmUrl) => set({ crmUrl })} error={errors.crmUrl} hint="Deals are sent here when a memo is ready. Must start with https://." />
      <TextField
        id="crm-secret"
        label="Signing secret"
        type="password"
        autoComplete="new-password"
        value={form.crmSecret}
        onChange={(crmSecret) => set({ crmSecret })}
        error={errors.crmSecret}
        hint={settings.crm_secret_set ? 'A secret is set. Type a new one to replace it.' : 'No secret set. 16 to 200 characters.'}
      />
      {settings.crm_secret_set ? <Badge tone="success">Secret set</Badge> : null}
    </fieldset>
  )
}

function SettingsFormView({ settings }: { readonly settings: FirmSettings }) {
  const [form, setForm] = useState<SettingsForm>(() => initialSettingsForm(settings))
  const [errors, setErrors] = useState<FieldErrors>({})
  const save = useUpdateSettings()
  const set = (patch: Partial<SettingsForm>) => setForm((current) => ({ ...current, ...patch }))
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const result = validate(settingsSchema, form)
    setErrors(result.ok ? {} : result.errors)
    if (result.ok) save.mutate(settingsChanges(result.data, settings), { onSuccess: () => set({ crmSecret: '' }) })
  }
  return (
    <form onSubmit={onSubmit} noValidate aria-label="Firm settings" className="max-w-xl space-y-4">
      <TextField id="budget" label="Monthly budget (USD)" value={form.budget} onChange={(budget) => set({ budget })} error={errors.budget} hint="Runs wait when the month's spend reaches this." />
      <CheckboxField id="auto-deep" label='Run deep research automatically for deals triaged "prioritize"' checked={form.autoDeep} onChange={(autoDeep) => set({ autoDeep })} />
      <TextField id="retention" label="Retention (days)" value={form.retention} onChange={(retention) => set({ retention })} error={errors.retention} hint="Leave empty to keep documents and memos indefinitely." />
      <CrmFields form={form} set={set} errors={errors} settings={settings} />
      <InlineError error={save.error} />
      {save.isSuccess ? <p role="status" className="text-sm text-green-800">Settings saved.</p> : null}
      <Button type="submit" disabled={save.isPending}>
        {save.isPending ? 'Saving…' : 'Save settings'}
      </Button>
    </form>
  )
}

function DisableCrm({ settings }: { readonly settings: FirmSettings }) {
  const disable = useUpdateSettings()
  if (!settings.crm_url && !settings.crm_secret_set) return <p className="text-sm text-ink-muted">The CRM webhook is off.</p>
  return (
    <div className="space-y-2">
      <Button variant="danger" onClick={() => disable.mutate({ crm_disable: true })} disabled={disable.isPending}>
        Disable CRM
      </Button>
      <InlineError error={disable.error} />
    </div>
  )
}

export function SettingsTab() {
  const settings = useSettings()
  if (settings.isPending) return <LoadingState label="Loading settings…" />
  if (!settings.data) return <ErrorState error={settings.error} title="Could not load the settings." onRetry={() => void settings.refetch()} />
  return (
    <div className="space-y-8">
      <IntakeAddress address={settings.data.intake_address} />
      <Section title="Settings">
        <SettingsFormView key={JSON.stringify(settings.data)} settings={settings.data} />
      </Section>
      <Section title="CRM">
        <DisableCrm settings={settings.data} />
      </Section>
    </div>
  )
}
