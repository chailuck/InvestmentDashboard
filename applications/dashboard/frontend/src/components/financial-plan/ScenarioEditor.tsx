'use client'

import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Plus, Trash2 } from 'lucide-react'
import { useFpScenarioMutations } from '@/hooks/useFinancialPlan'
import { financialPlanService, type PlanItem, type Scenario } from '@/services/financialPlan'
import {
  formToOverrides, isEmptyOverrides, overridesToForm, type AmountRow, type OverrideFormState, type ReturnRow,
} from '@/lib/financial-plan-overrides'
import type { FormErrors } from '@/lib/financial-plan-forms'
import { DisclaimerBanner, FormActions, FpErrorBanner, Modal, NumberField, SelectField, TextField } from './common'
import { SummaryTiles, useValueMode } from './ProjectionViews'

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="border border-border/40 rounded-lg p-3 space-y-3">
      <legend className="px-1 text-xs font-semibold text-ink-primary">{title}</legend>
      {children}
    </fieldset>
  )
}

function RowsEditor<R extends { planItemId: string }>({
  label, rows, onChange, options, valueKey, valueLabel, error, blank,
}: {
  label: string
  rows: R[]
  onChange: (rows: R[]) => void
  options: PlanItem[]
  valueKey: keyof R & string
  valueLabel: string
  error?: string
  blank: R
}) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink-secondary">{label}</span>
        <button type="button" className="btn-ghost text-xs px-2 py-1" onClick={() => onChange([...rows, { ...blank, planItemId: options[0]?.id ?? '' }])}
          disabled={options.length === 0} aria-label={`Add ${label}`}>
          <Plus className="w-3 h-3" aria-hidden="true" /> Add
        </button>
      </div>
      {rows.map((r, idx) => (
        <div key={idx} className="grid grid-cols-[1fr_8rem_auto] gap-2 items-end">
          <SelectField
            label={`${label} item ${idx + 1}`}
            value={r.planItemId}
            onChange={v => onChange(rows.map((x, i) => (i === idx ? { ...x, planItemId: v } : x)))}
            options={[{ value: '', label: 'Select...' }, ...options.map(o => ({ value: o.id, label: o.name }))]}
          />
          <NumberField
            label={valueLabel}
            value={String(r[valueKey] ?? '')}
            onChange={v => onChange(rows.map((x, i) => (i === idx ? { ...x, [valueKey]: v } : x)))}
          />
          <button type="button" className="btn-icon mb-0.5" aria-label={`Remove ${label} row ${idx + 1}`} onClick={() => onChange(rows.filter((_, i) => i !== idx))}>
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      ))}
      {error && <p role="alert" className="text-[11px] text-loss">{error}</p>}
    </div>
  )
}

/** Create / edit a scenario: four lever sections + an unsaved what-if preview. */
export function ScenarioEditor({
  planId, items, scenario, onClose,
}: { planId: string; items: PlanItem[]; scenario?: Scenario; onClose: () => void }) {
  const m = useFpScenarioMutations(planId)
  const [mode] = useValueMode()
  const [name, setName] = useState(scenario?.name ?? '')
  const [description, setDescription] = useState(scenario?.description ?? '')
  const [form, setForm] = useState<OverrideFormState>(() => overridesToForm(scenario?.overrides))
  const [errors, setErrors] = useState<FormErrors>({})
  const set = <K extends keyof OverrideFormState>(k: K, v: OverrideFormState[K]) => setForm(f => ({ ...f, [k]: v }))
  const preview = useMutation({
    mutationFn: (overrides: NonNullable<ReturnType<typeof formToOverrides>['overrides']>) =>
      financialPlanService.project(planId, { overrides }),
  })

  const liabilities = items.filter(i => i.kind === 'liability')
  const assets = items.filter(i => i.kind === 'asset')
  const mutation = scenario ? m.update : m.create

  const build = () => {
    const errs: FormErrors = {}
    if (!name.trim()) errs.name = 'Scenario name is required'
    else if (name.trim().length > 255) errs.name = 'Name must be at most 255 characters'
    const { errors: oErrs, overrides } = formToOverrides(form)
    Object.assign(errs, oErrs)
    if (overrides && isEmptyOverrides(overrides)) errs.form = 'Change at least one lever'
    setErrors(errs)
    return Object.keys(errs).length === 0 ? overrides : null
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const overrides = build()
    if (!overrides) return
    const input = { name: name.trim(), description: description.trim() || null, overrides }
    try {
      if (scenario) await m.update.mutateAsync({ id: scenario.id, input })
      else await m.create.mutateAsync(input)
      toast.success('Scenario saved')
      onClose()
    } catch { /* surfaced via mutation.error */ }
  }

  const runPreview = () => {
    const { errors: oErrs, overrides } = formToOverrides(form)
    setErrors(prev => ({ ...prev, ...oErrs }))
    if (overrides) preview.mutate(overrides)
  }

  return (
    <Modal title={scenario ? 'Edit scenario' : 'New scenario'} onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div className="grid sm:grid-cols-2 gap-3">
          <TextField label="Scenario name" value={name} onChange={setName} error={errors.name} maxLength={255} required />
          <TextField label="Description" value={description} onChange={setDescription} />
        </div>

        <Section title="Retirement timing">
          <NumberField label="Retire at age" value={form.retirementAge} onChange={v => set('retirementAge', v)} error={errors.retirementAge}
            hint="Blank keeps the plan's retirement age" />
        </Section>

        <Section title="Cash flow">
          <div className="grid sm:grid-cols-2 gap-3">
            <NumberField label="Extra monthly savings (THB)" value={form.extraMonthlySavings} onChange={v => set('extraMonthlySavings', v)} error={errors.extraMonthlySavings} />
            <NumberField label="Living expense reduction (%)" value={form.livingExpenseReductionPct} onChange={v => set('livingExpenseReductionPct', v)} error={errors.livingExpenseReductionPct} />
            <NumberField label="Income increase (THB per month)" value={form.incomeIncreaseMonthly} onChange={v => set('incomeIncreaseMonthly', v)} error={errors.incomeIncreaseMonthly} />
            <NumberField label="Income increase (%)" value={form.incomeIncreasePct} onChange={v => set('incomeIncreasePct', v)} error={errors.incomeIncreasePct} />
          </div>
          <RowsEditor<AmountRow> label="Debt lump sum" rows={form.debtLumpSums} onChange={r => set('debtLumpSums', r)} options={liabilities}
            valueKey="amount" valueLabel="Amount (THB)" error={errors.debtLumpSums} blank={{ planItemId: '', amount: '' }} />
          <RowsEditor<AmountRow> label="Extra debt payment" rows={form.extraDebtPayments} onChange={r => set('extraDebtPayments', r)} options={liabilities}
            valueKey="amount" valueLabel="Per month (THB)" error={errors.extraDebtPayments} blank={{ planItemId: '', amount: '' }} />
        </Section>

        <Section title="Retirement income">
          <div className="grid sm:grid-cols-2 gap-3">
            <NumberField label="Target monthly income (THB)" value={form.targetMonthlyIncome} onChange={v => set('targetMonthlyIncome', v)} error={errors.targetMonthlyIncome} />
            <NumberField label="Target reduction (%)" value={form.targetReductionPct} onChange={v => set('targetReductionPct', v)} error={errors.targetReductionPct} />
          </div>
        </Section>

        <Section title="Investment returns">
          <div className="grid sm:grid-cols-2 gap-3">
            <NumberField label="Return shift (percentage points)" value={form.returnShiftPct} onChange={v => set('returnShiftPct', v)} error={errors.returnShiftPct}
              hint="Added to every asset's return" />
            <NumberField label="Default return (%)" value={form.defaultReturnPct} onChange={v => set('defaultReturnPct', v)} error={errors.defaultReturnPct} />
          </div>
          <RowsEditor<ReturnRow> label="Per-asset return" rows={form.itemReturns} onChange={r => set('itemReturns', r)} options={assets}
            valueKey="returnPct" valueLabel="Return (%)" error={errors.itemReturns} blank={{ planItemId: '', returnPct: '' }} />
        </Section>

        {errors.form && <p role="alert" className="text-xs text-loss">{errors.form}</p>}

        {preview.data && (
          <div className="space-y-2" aria-label="Preview result">
            <SummaryTiles summary={preview.data.summary} mode={mode} />
            <DisclaimerBanner />
          </div>
        )}
        <FpErrorBanner error={preview.error} />
        <FpErrorBanner error={mutation.error} />

        <div className="flex flex-wrap justify-between gap-2">
          <button type="button" className="btn-ghost text-sm px-4 py-1.5 border border-border/50" onClick={runPreview} disabled={preview.isPending}>
            Preview (not saved)
          </button>
          <FormActions busy={mutation.isPending} submitLabel="Save scenario" onCancel={onClose} />
        </div>
      </form>
    </Modal>
  )
}
