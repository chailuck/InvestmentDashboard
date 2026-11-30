'use client'

import { useCallback, useState } from 'react'
import { X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { fmtMoney, fmtPercent, warningMessage } from '@/lib/financial-plan-format'
import type { PlanWarning, ProjectionSummary, ProjectionYear } from '@/services/financialPlan'
import type { ValueMode } from './FpCharts'

// ── Real / nominal preference (a UI preference only; no financial data) ──────

const MODE_KEY = 'fp.valueMode'

export function useValueMode(): [ValueMode, (m: ValueMode) => void] {
  const [mode, setModeState] = useState<ValueMode>(() => {
    try {
      return window.localStorage.getItem(MODE_KEY) === 'nominal' ? 'nominal' : 'real'
    } catch {
      return 'real'
    }
  })
  const setMode = useCallback((m: ValueMode) => {
    setModeState(m)
    try { window.localStorage.setItem(MODE_KEY, m) } catch { /* storage unavailable */ }
  }, [])
  return [mode, setMode]
}

export function RealNominalToggle({ mode, onChange }: { mode: ValueMode; onChange: (m: ValueMode) => void }) {
  return (
    <div role="group" aria-label="Value basis" className="inline-flex rounded-lg border border-border/60 overflow-hidden text-xs">
      {(['real', 'nominal'] as const).map(m => (
        <button
          key={m}
          type="button"
          aria-pressed={mode === m}
          onClick={() => onChange(m)}
          className={cn(
            'px-3 py-1.5 capitalize',
            mode === m ? 'bg-brand-500/20 text-brand-400 font-medium' : 'text-ink-muted hover:text-ink-primary',
          )}
        >
          {m === 'real' ? "Real (today's money)" : 'Nominal'}
        </button>
      ))}
    </div>
  )
}

// ── Summary tiles ─────────────────────────────────────────────────────────────

function Tile({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: 'good' | 'bad' }) {
  return (
    <div className="card p-3">
      <dt className="metric-label">{label}</dt>
      <dd className={cn('text-lg font-bold tabular-nums', tone === 'good' && 'text-gain', tone === 'bad' && 'text-loss', !tone && 'text-ink-primary')}>
        {value}
      </dd>
      {sub && <p className="text-[11px] text-ink-muted mt-0.5">{sub}</p>}
    </div>
  )
}

export function SummaryTiles({ summary, mode }: { summary: ProjectionSummary; mode: ValueMode }) {
  const pick = (v: { nominal: number; real: number }) => v[mode]
  const gap = summary.meetsTarget ? pick(summary.surplus) : pick(summary.shortfall)
  return (
    <div className="space-y-3">
      <p
        role="status"
        className={cn(
          'text-sm font-medium rounded-lg px-3 py-2 border',
          summary.meetsTarget ? 'text-gain bg-gain/10 border-gain/30' : 'text-loss bg-loss/10 border-loss/30',
        )}
      >
        {summary.meetsTarget
          ? 'On track: projected assets meet the retirement target.'
          : `Shortfall: projected assets do not meet the target${summary.depletionAge !== null ? ` - assets run out at age ${summary.depletionAge}` : ''}.`}
      </p>
      <dl className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Tile label="Required at retirement" value={fmtMoney(pick(summary.requiredCapital))} />
        <Tile label="Projected at retirement" value={fmtMoney(pick(summary.projectedAtRetirement))} />
        <Tile label={summary.meetsTarget ? 'Surplus' : 'Shortfall'} value={fmtMoney(gap)} tone={summary.meetsTarget ? 'good' : 'bad'} />
        <Tile label="Funded ratio" value={fmtPercent(summary.fundedRatio, 1)} />
        <Tile label="Ending balance" value={fmtMoney(pick(summary.endingBalance))} />
        <Tile label="Depletion age" value={summary.depletionAge !== null ? String(summary.depletionAge) : 'Not depleted'} />
        <Tile label="Blended return" value={fmtPercent(summary.blendedReturnRate)} />
        <Tile label="Net worth now" value={fmtMoney(summary.netWorthNow)} />
      </dl>
    </div>
  )
}

// ── Warnings ──────────────────────────────────────────────────────────────────

export function WarningCallouts({ warnings }: { warnings: PlanWarning[] }) {
  const [dismissed, setDismissed] = useState<Set<number>>(new Set())
  const visible = warnings.map((w, i) => ({ w, i })).filter(({ i }) => !dismissed.has(i))
  if (visible.length === 0) return null
  return (
    <ul className="space-y-2" aria-label="Projection notices">
      {visible.map(({ w, i }) => (
        <li key={i} role="note" className="flex items-start gap-2 text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
          <span className="flex-1">{warningMessage(w)}</span>
          <button
            type="button"
            aria-label="Dismiss notice"
            className="shrink-0"
            onClick={() => setDismissed(prev => new Set(prev).add(i))}
          >
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </li>
      ))}
    </ul>
  )
}

// ── Table ─────────────────────────────────────────────────────────────────────

/** Year-by-year numbers: the textual alternative to the chart. */
export function ProjectionTable({ years, mode }: { years: ProjectionYear[]; mode: ValueMode }) {
  if (years.length === 0) return <p className="text-sm text-ink-muted">No projection rows.</p>
  return (
    <div className="card overflow-x-auto max-h-96">
      <table className="data-table">
        <caption className="sr-only">Year-by-year projection ({mode} terms for balances; cash flows are nominal)</caption>
        <thead>
          <tr>
            <th scope="col">Age</th><th scope="col">Year</th><th scope="col">Phase</th>
            <th scope="col" className="text-right">Income (nominal)</th>
            <th scope="col" className="text-right">Living (nominal)</th>
            <th scope="col" className="text-right">Future expenses (nominal)</th>
            <th scope="col" className="text-right">Withdrawal (nominal)</th>
            <th scope="col" className="text-right">Unmet need (nominal)</th>
            <th scope="col" className="text-right">Assets ({mode})</th>
            <th scope="col" className="text-right">Net worth ({mode})</th>
          </tr>
        </thead>
        <tbody>
          {years.map(y => (
            <tr key={y.year}>
              <td>{y.age}</td><td>{y.year}</td><td className="capitalize">{y.phase}</td>
              <td className="text-right tabular-nums">{fmtMoney(y.incomeNominal)}</td>
              <td className="text-right tabular-nums">{fmtMoney(y.livingExpenseNominal)}</td>
              <td className="text-right tabular-nums">{fmtMoney(y.futureExpenseNominal)}</td>
              <td className="text-right tabular-nums">{fmtMoney(y.withdrawalNominal)}</td>
              <td className="text-right tabular-nums">{fmtMoney(y.unmetNeedNominal)}</td>
              <td className="text-right tabular-nums">{fmtMoney(mode === 'real' ? y.assetsEndReal : y.assetsEndNominal)}</td>
              <td className="text-right tabular-nums">{fmtMoney(mode === 'real' ? y.netWorthEndReal : y.netWorthEndNominal)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
