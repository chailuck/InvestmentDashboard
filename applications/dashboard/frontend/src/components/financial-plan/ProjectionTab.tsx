'use client'

import { useMemo, useState } from 'react'
import { useFpProjection, useFpScenarios } from '@/hooks/useFinancialPlan'
import type { ProjectionRequest } from '@/services/financialPlan'
import { DisclaimerBanner, FpErrorBanner, LoadingBlock, SelectField } from './common'
import { ProjectionChart } from './FpCharts'
import { ProjectionTable, RealNominalToggle, SummaryTiles, WarningCallouts, useValueMode } from './ProjectionViews'

/**
 * Projection tab. The projection runs on tab open and re-runs whenever the
 * plan's data is mutated (mutations invalidate the plan's cache); assumptions
 * are saved explicitly, so there is no per-keystroke trigger to debounce.
 */
export function ProjectionTab({ planId }: { planId: string }) {
  const [mode, setMode] = useValueMode()
  const [scenarioId, setScenarioId] = useState('')
  const scenariosQ = useFpScenarios(planId)
  const body = useMemo<ProjectionRequest>(() => (scenarioId ? { scenarioId } : {}), [scenarioId])
  const q = useFpProjection(planId, body)
  const result = q.data

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 justify-between">
        <SelectField
          label="Scenario"
          value={scenarioId}
          onChange={setScenarioId}
          className="min-w-[220px]"
          options={[{ value: '', label: 'Base plan' }, ...(scenariosQ.data ?? []).map(s => ({ value: s.id, label: s.name }))]}
        />
        <RealNominalToggle mode={mode} onChange={setMode} />
      </div>

      {q.isLoading ? (
        <LoadingBlock label="Running projection..." />
      ) : q.isError ? (
        <FpErrorBanner error={q.error} onRetry={() => q.refetch()} />
      ) : result ? (
        <>
          <SummaryTiles summary={result.summary} mode={mode} />
          <WarningCallouts warnings={result.warnings} />
          <section className="card p-4 space-y-2" aria-label="Projection chart">
            <ProjectionChart
              years={result.years}
              mode={mode}
              retirementAge={result.retirementAge}
              depletionAge={result.summary.depletionAge}
              requiredCapital={result.summary.requiredCapital[mode]}
            />
          </section>
          <details className="space-y-2">
            <summary className="text-xs text-ink-secondary cursor-pointer">Year-by-year table</summary>
            <div className="mt-2"><ProjectionTable years={result.years} mode={mode} /></div>
          </details>
          <p className="text-[11px] text-ink-muted">
            {result.inputsEcho.includedItems} item(s) included, {result.inputsEcho.excludedItems} excluded. Current age {result.currentAge}.
          </p>
          <DisclaimerBanner />
        </>
      ) : null}
    </div>
  )
}
