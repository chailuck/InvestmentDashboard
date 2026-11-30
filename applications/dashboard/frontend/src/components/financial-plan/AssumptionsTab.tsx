'use client'

import { useEffect, useState, type FormEvent } from 'react'
import toast from 'react-hot-toast'
import { useFpUpdatePlan } from '@/hooks/useFinancialPlan'
import type { PlanDetail } from '@/services/financialPlan'
import { planToForm, validatePlanForm, type FormErrors, type PlanFormState } from '@/lib/financial-plan-forms'
import { fmtMoney } from '@/lib/financial-plan-format'
import { FormActions, FpErrorBanner, NumberField, SelectField, TextField } from './common'

/**
 * Plan assumptions + retirement target. Saves with the plan's `rowVersion`;
 * a 409 is shown as "changed elsewhere" with a Reload action.
 */
export function AssumptionsTab({ plan, onReload }: { plan: PlanDetail; onReload: () => void }) {
  const update = useFpUpdatePlan(plan.id)
  const [form, setForm] = useState<PlanFormState>(() => planToForm(plan))
  const [errors, setErrors] = useState<FormErrors>({})
  const set = <K extends keyof PlanFormState>(k: K, v: PlanFormState[K]) => setForm(f => ({ ...f, [k]: v }))

  // Re-seed whenever a newer saved version arrives (after save / reload).
  useEffect(() => {
    setForm(planToForm(plan))
  }, [plan.rowVersion]) // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const { errors: errs, payload } = validatePlanForm(form)
    setErrors(errs)
    if (!payload) return
    try {
      await update.mutateAsync({ ...payload, rowVersion: plan.rowVersion })
      toast.success('Assumptions saved')
    } catch {
      /* surfaced via update.error */
    }
  }

  const reload = () => {
    update.reset()
    onReload()
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4" aria-label="Plan assumptions">
      <section className="card p-4 space-y-3" aria-labelledby="fp-general">
        <h2 id="fp-general" className="text-sm font-semibold text-ink-primary">General</h2>
        <div className="grid sm:grid-cols-2 gap-3">
          <TextField label="Plan name" value={form.name} onChange={v => set('name', v)} error={errors.name} maxLength={255} required />
          <TextField label="Description" value={form.description} onChange={v => set('description', v)} error={errors.description} />
          <NumberField label="Retirement age" value={form.retirementAge} onChange={v => set('retirementAge', v)} error={errors.retirementAge} />
          <NumberField label="Lifespan age" value={form.lifespanAge} onChange={v => set('lifespanAge', v)} error={errors.lifespanAge}
            hint="Age the plan must last until" />
          <NumberField label="Inflation (% per year)" value={form.inflationPct} onChange={v => set('inflationPct', v)} error={errors.inflationPct} />
          <NumberField label="Default return (% per year)" value={form.defaultReturnPct} onChange={v => set('defaultReturnPct', v)} error={errors.defaultReturnPct}
            hint="Used for assets without their own return" />
        </div>
      </section>

      <section className="card p-4 space-y-3" aria-labelledby="fp-target">
        <h2 id="fp-target" className="text-sm font-semibold text-ink-primary">Retirement target</h2>
        <div className="grid sm:grid-cols-2 gap-3">
          <NumberField label="Current living expense (THB per month)" value={form.currentLivingExpenseMonthly}
            onChange={v => set('currentLivingExpenseMonthly', v)} error={errors.currentLivingExpenseMonthly} />
          <SelectField
            label="Retirement expenses based on"
            value={form.retirementExpenseMode}
            onChange={v => set('retirementExpenseMode', v)}
            options={[
              { value: 'ratio', label: 'Share of current expenses' },
              { value: 'amount', label: 'Fixed monthly amount' },
            ]}
          />
          {form.retirementExpenseMode === 'ratio' ? (
            <NumberField label="Share of current expenses (%)" value={form.retirementExpenseRatioPct}
              onChange={v => set('retirementExpenseRatioPct', v)} error={errors.retirementExpenseRatioPct} />
          ) : (
            <NumberField label="Retirement expense (THB per month)" value={form.retirementExpenseAmountMonthly}
              onChange={v => set('retirementExpenseAmountMonthly', v)} error={errors.retirementExpenseAmountMonthly} />
          )}
          <NumberField label="Target monthly income override (THB)" value={form.targetMonthlyIncome}
            onChange={v => set('targetMonthlyIncome', v)} error={errors.targetMonthlyIncome}
            hint="Leave blank to derive it from the expense settings" />
        </div>
        <p className="text-xs text-ink-secondary" data-testid="effective-target">
          Effective target income (today&apos;s money): <strong className="text-ink-primary">{fmtMoney(plan.effectiveTargetMonthlyIncome)}</strong> per month
        </p>
      </section>

      <FpErrorBanner error={update.error} onReload={reload} />
      <FormActions busy={update.isPending} submitLabel="Save assumptions" />
    </form>
  )
}
