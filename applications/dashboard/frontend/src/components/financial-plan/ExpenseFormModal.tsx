'use client'

import { useState, type FormEvent } from 'react'
import type { PlanExpenseInput } from '@/services/financialPlan'
import {
  EXPENSE_CATEGORIES, validateExpenseForm, type ExpenseFormState, type FormErrors,
} from '@/lib/financial-plan-forms'
import { CheckboxField, FormActions, FpErrorBanner, Modal, NumberField, SelectField, TextField } from './common'

/** Create / edit form shared by the expense library and plan expenses. */
export function ExpenseFormModal({
  title, initial, showEnabled, busy, error, onClose, onSubmit,
}: {
  title: string
  initial: ExpenseFormState
  showEnabled?: boolean
  busy: boolean
  error: unknown
  onClose: () => void
  onSubmit: (payload: PlanExpenseInput) => Promise<void>
}) {
  const [form, setForm] = useState<ExpenseFormState>(initial)
  const [errors, setErrors] = useState<FormErrors>({})
  const set = <K extends keyof ExpenseFormState>(k: K, v: ExpenseFormState[K]) => setForm(f => ({ ...f, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const { errors: errs, payload } = validateExpenseForm(form)
    setErrors(errs)
    if (!payload) return
    try { await onSubmit(payload) } catch { /* surfaced via `error` */ }
  }

  return (
    <Modal title={title} onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div className="grid sm:grid-cols-2 gap-3">
          <TextField label="Name" value={form.name} onChange={v => set('name', v)} error={errors.name} maxLength={255} required />
          <SelectField label="Category" value={form.category} onChange={v => set('category', v)} options={EXPENSE_CATEGORIES} />
          <NumberField label="Amount (THB)" value={form.amount} onChange={v => set('amount', v)} error={errors.amount}
            hint="In today's money" />
          <SelectField
            label="Type"
            value={form.kind}
            onChange={v => set('kind', v)}
            options={[{ value: 'one_time', label: 'One-time' }, { value: 'recurring', label: 'Recurring' }]}
          />
          <NumberField label="Start year" value={form.startYear} onChange={v => set('startYear', v)} error={errors.startYear} />
          {form.kind === 'recurring' && (
            <>
              <NumberField label="End year" value={form.endYear} onChange={v => set('endYear', v)} error={errors.endYear} />
              <SelectField
                label="Frequency"
                value={form.frequency}
                onChange={v => set('frequency', v)}
                options={[
                  { value: 'monthly', label: 'Monthly' },
                  { value: 'quarterly', label: 'Quarterly' },
                  { value: 'annual', label: 'Annual' },
                  { value: 'every_n_years', label: 'Every N years' },
                ]}
              />
              {form.frequency === 'every_n_years' && (
                <NumberField label="Interval (years)" value={form.intervalYears} onChange={v => set('intervalYears', v)} error={errors.intervalYears} />
              )}
            </>
          )}
          <NumberField label="Real growth (% per year)" value={form.growthPct} onChange={v => set('growthPct', v)} error={errors.growthPct}
            hint="Above inflation" />
        </div>
        <TextField label="Note" value={form.note} onChange={v => set('note', v)} error={errors.note} maxLength={2000} />
        {showEnabled && <CheckboxField label="Include in projections" checked={form.enabled} onChange={v => set('enabled', v)} />}
        <FpErrorBanner error={error} />
        <FormActions busy={busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}
