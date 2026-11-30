'use client'

import { useMemo, useState } from 'react'
import { useFpCompare } from '@/hooks/useFinancialPlan'
import type { CompareRequest, Scenario } from '@/services/financialPlan'
import { fmtMoney, fmtPercent } from '@/lib/financial-plan-format'
import { CheckboxField, DisclaimerBanner, FpErrorBanner, LoadingBlock } from './common'
import { CompareChart } from './FpCharts'
import { RealNominalToggle, useValueMode } from './ProjectionViews'

const MAX_SCENARIOS = 5

const signed = (n: number | null | undefined, fmt: (v: number) => string) =>
  n === null || n === undefined ? '-' : `${n > 0 ? '+' : n < 0 ? '-' : ''}${fmt(Math.abs(n))}`

/** Side-by-side comparison of the base plan and up to five scenarios. */
export function ComparePanel({ planId, scenarios }: { planId: string; scenarios: Scenario[] }) {
  const [mode, setMode] = useValueMode()
  const [includeBase, setIncludeBase] = useState(true)
  const [picked, setPicked] = useState<string[]>([])
  const [request, setRequest] = useState<CompareRequest | null>(null)

  const placeholder = useMemo<CompareRequest>(() => ({ includeBase: true, scenarioIds: [] }), [])
  const q = useFpCompare(planId, request ?? placeholder, request !== null)

  const runCount = (includeBase ? 1 : 0) + picked.length
  const canRun = runCount >= 1
  const toggle = (id: string) =>
    setPicked(prev => (prev.includes(id) ? prev.filter(x => x !== id) : prev.length >= MAX_SCENARIOS ? prev : [...prev, id]))

  const result = request ? q.data : undefined
  const deltaFor = (scenarioId: string | null) => result?.deltas.find(d => d.scenarioId === scenarioId)?.vsBase

  return (
    <section className="card p-4 space-y-4" aria-labelledby="fp-compare">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="fp-compare" className="text-sm font-semibold text-ink-primary">Compare</h2>
        <RealNominalToggle mode={mode} onChange={setMode} />
      </div>

      <fieldset className="space-y-2">
        <legend className="text-xs text-ink-secondary mb-1">Choose runs (base plus up to {MAX_SCENARIOS} scenarios)</legend>
        <CheckboxField label="Base plan" checked={includeBase} onChange={setIncludeBase} />
        {scenarios.map(s => (
          <CheckboxField key={s.id} label={s.name} checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
        ))}
        {scenarios.length === 0 && <p className="text-xs text-ink-muted">Create a scenario to compare it with the base plan.</p>}
      </fieldset>

      <button
        type="button"
        className="btn-primary text-xs px-3 py-1.5"
        disabled={!canRun || q.isFetching}
        onClick={() => setRequest({ includeBase, scenarioIds: picked })}
      >
        Run comparison
      </button>

      {request && q.isLoading ? (
        <LoadingBlock label="Comparing..." />
      ) : request && q.isError ? (
        <FpErrorBanner error={q.error} onRetry={() => q.refetch()} />
      ) : result ? (
        <div className="space-y-4">
          <CompareChart runs={result.runs} mode={mode} />
          <div className="overflow-x-auto">
            <table className="data-table">
              <caption className="sr-only">Comparison of runs (values in {mode} terms; deltas versus the base plan)</caption>
              <thead>
                <tr>
                  <th scope="col">Run</th><th scope="col">Meets target</th><th scope="col">Depletion age</th>
                  <th scope="col" className="text-right">Funded ratio</th>
                  <th scope="col" className="text-right">Shortfall</th>
                  <th scope="col" className="text-right">Required capital</th>
                  <th scope="col" className="text-right">Ending balance</th>
                </tr>
              </thead>
              <tbody>
                {result.runs.map((r, i) => {
                  const d = deltaFor(r.scenarioId)
                  return (
                    <tr key={`${r.label}-${i}`}>
                      <th scope="row" className="text-left font-medium">{r.label}</th>
                      <td>{r.summary.meetsTarget ? 'Yes' : 'No'}</td>
                      <td>
                        {r.summary.depletionAge ?? 'None'}
                        {d?.depletionAgeDelta != null && <span className="text-ink-muted"> ({signed(d.depletionAgeDelta, String)})</span>}
                      </td>
                      <td className="text-right tabular-nums">
                        {fmtPercent(r.summary.fundedRatio, 1)}
                        {d?.fundedRatioDelta != null && <span className="text-ink-muted"> ({signed(d.fundedRatioDelta * 100, v => `${v.toFixed(1)}pp`)})</span>}
                      </td>
                      <td className="text-right tabular-nums">
                        {fmtMoney(r.summary.shortfall[mode])}
                        {d && <span className="text-ink-muted"> ({signed(d.shortfallRealDelta, fmtMoney)})</span>}
                      </td>
                      <td className="text-right tabular-nums">
                        {fmtMoney(r.summary.requiredCapital[mode])}
                        {d && <span className="text-ink-muted"> ({signed(d.requiredCapitalRealDelta, fmtMoney)})</span>}
                      </td>
                      <td className="text-right tabular-nums">
                        {fmtMoney(r.summary.endingBalance[mode])}
                        {d && <span className="text-ink-muted"> ({signed(d.endingBalanceRealDelta, fmtMoney)})</span>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="text-[11px] text-ink-muted">Figures in brackets are changes versus the base plan, in today&apos;s money.</p>
          <DisclaimerBanner />
        </div>
      ) : null}
    </section>
  )
}
