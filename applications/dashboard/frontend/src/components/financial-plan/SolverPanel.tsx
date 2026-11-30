'use client'

import { useState, type FormEvent } from 'react'
import { useFpSolve } from '@/hooks/useFinancialPlan'
import type { Scenario, SolveResult, SolverLever } from '@/services/financialPlan'
import { fmtMoney, fmtPercent, warningMessage } from '@/lib/financial-plan-format'
import { DisclaimerBanner, FpErrorBanner, SelectField, TextField } from './common'
import { SummaryTiles, useValueMode } from './ProjectionViews'

export const SOLVER_LEVERS: { value: SolverLever; label: string; help: string }[] = [
  { value: 'retirement_age', label: 'Earliest retirement age', help: 'The earliest age at which the target is met.' },
  { value: 'extra_monthly_savings', label: 'Extra monthly savings needed', help: 'Additional saving per month to meet the target.' },
  { value: 'income_increase', label: 'Income increase needed', help: 'Extra monthly income needed to meet the target.' },
  { value: 'max_sustainable_income', label: 'Maximum sustainable retirement income', help: 'The most monthly income your assets can sustain.' },
  { value: 'required_return', label: 'Required investment return', help: 'The return needed to meet the target.' },
]

const ADDITIVE_LEVERS = new Set(['extra_monthly_savings', 'income_increase'])

export const SOLVED_REASONS: Record<string, string> = {
  cap_reached: 'Limited by the search cap; the true maximum may be higher.',
  not_converged: 'Approximate: the search did not fully converge.',
}

export const UNREACHABLE_REASONS: Record<string, string> = {
  cap_reached: 'Even the maximum value tried does not meet the target.',
  timeout: 'The search timed out before finding an answer.',
  not_converged: 'The search did not converge on a reliable answer.',
  obligations_exceed_assets: 'Your obligations exceed your assets, so no income can be sustained.',
}

/** Formats a solver value according to its unit (age | thb_per_month | rate). */
export function formatSolverValue(value: number | null, unit: string): string {
  if (value === null) return '-'
  if (unit === 'age') return `age ${Math.round(value)}`
  if (unit === 'thb_per_month') return `${fmtMoney(value)} per month`
  if (unit === 'rate') return `${fmtPercent(value)} per year`
  return String(value)
}

/** Renders a solver outcome: solved / already_met / unreachable. */
export function SolverResultView({ result }: { result: SolveResult }) {
  const [mode] = useValueMode()
  const lever = SOLVER_LEVERS.find(l => l.value === result.lever)?.label ?? result.lever
  return (
    <div className="space-y-3" aria-label="Solver result">
      {result.status === 'solved' && (
        <div role="status" data-testid="solver-outcome" className="rounded-lg border border-gain/30 bg-gain/10 px-3 py-2 text-sm text-gain">
          <p className="font-semibold">Solved - {lever}: {formatSolverValue(result.value, result.unit)}</p>
          {result.baselineValue !== null && (
            <p className="text-xs">Current plan: {formatSolverValue(result.baselineValue, result.unit)}</p>
          )}
          {ADDITIVE_LEVERS.has(result.lever) && (
            <p className="text-xs">Total lever value; includes any amount already set in your base scenario.</p>
          )}
          {result.reason && (
            <p className="text-xs" data-testid="solver-solved-reason">{SOLVED_REASONS[result.reason] ?? result.reason}</p>
          )}
          {result.targetReduction != null && result.targetReduction > 0 && (
            <p className="text-xs">Target income would be reduced by {fmtMoney(result.targetReduction)} per month.</p>
          )}
        </div>
      )}
      {result.status === 'already_met' && (
        <div role="status" data-testid="solver-outcome" className="rounded-lg border border-brand-500/30 bg-brand-500/10 px-3 py-2 text-sm text-brand-400">
          <p className="font-semibold">Already met - your plan meets the target without any change.</p>
          {result.baselineValue !== null && (
            <p className="text-xs">Current value: {formatSolverValue(result.baselineValue, result.unit)}</p>
          )}
        </div>
      )}
      {result.status === 'unreachable' && (
        <div role="alert" className="rounded-lg border border-loss/30 bg-loss/10 px-3 py-2 text-sm text-loss">
          <p className="font-semibold">Unreachable - this lever alone cannot meet the target.</p>
          {result.reason === 'timeout' && result.value !== null && (
            <p className="text-xs" data-testid="solver-best-so-far">
              Timed out; best so far: {formatSolverValue(result.value, result.unit)}.
              {ADDITIVE_LEVERS.has(result.lever) && ' Total lever value; includes any amount already set in your base scenario.'}
            </p>
          )}
          {result.reason && <p className="text-xs">{UNREACHABLE_REASONS[result.reason] ?? result.reason}</p>}
          {result.closest && (
            <p className="text-xs">
              Closest found: {formatSolverValue(result.closest.value, result.unit)}, leaving an unmet need of {fmtMoney(result.closest.unmetNeedReal)} (today&apos;s money).
            </p>
          )}
        </div>
      )}
      {result.confirmedSummary && <SummaryTiles summary={result.confirmedSummary} mode={mode} />}
      {result.warnings.length > 0 && (
        <ul className="space-y-1">
          {result.warnings.map((w, i) => <li key={i} className="text-xs text-amber-300">{warningMessage(w)}</li>)}
        </ul>
      )}
      {result.savedScenarioId && <p role="status" className="text-xs text-ink-secondary">Saved as a scenario.</p>}
      <p className="text-[11px] text-ink-muted">
        {result.iterations} iterations, {result.evaluations} evaluations.
      </p>
      <DisclaimerBanner />
    </div>
  )
}

/** Runs a solver on explicit click only (never automatic). */
export function SolverPanel({ planId, scenarios }: { planId: string; scenarios: Scenario[] }) {
  const solve = useFpSolve(planId)
  const [lever, setLever] = useState<SolverLever>('retirement_age')
  const [baseScenarioId, setBaseScenarioId] = useState('')
  const [saveName, setSaveName] = useState('')
  const [nameError, setNameError] = useState<string | null>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const trimmed = saveName.trim()
    if (saveName !== '' && !trimmed) return setNameError('Name must not be blank')
    if (trimmed.length > 255) return setNameError('Name must be at most 255 characters')
    setNameError(null)
    try {
      await solve.mutateAsync({
        lever,
        baseScenarioId: baseScenarioId || null,
        saveAsScenario: trimmed ? { name: trimmed } : null,
      })
    } catch { /* surfaced via solve.error */ }
  }

  const help = SOLVER_LEVERS.find(l => l.value === lever)?.help

  return (
    <section className="card p-4 space-y-3" aria-labelledby="fp-solver">
      <h2 id="fp-solver" className="text-sm font-semibold text-ink-primary">Solver</h2>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div className="grid sm:grid-cols-2 gap-3">
          <SelectField label="Solve for" value={lever} onChange={setLever}
            options={SOLVER_LEVERS.map(l => ({ value: l.value, label: l.label }))} hint={help} />
          <SelectField label="Starting from" value={baseScenarioId} onChange={setBaseScenarioId}
            options={[{ value: '', label: 'Base plan' }, ...scenarios.map(s => ({ value: s.id, label: s.name }))]} />
          <TextField label="Save answer as scenario (optional)" value={saveName} onChange={setSaveName} error={nameError} maxLength={255} />
        </div>
        <button type="submit" className="btn-primary text-xs px-3 py-1.5" disabled={solve.isPending}>
          {solve.isPending ? 'Solving...' : 'Run solver'}
        </button>
      </form>
      <FpErrorBanner error={solve.error} />
      {solve.data && <SolverResultView result={solve.data} />}
    </section>
  )
}
