'use client'

import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { cn } from '@/lib/utils'
import {
  AxisX,
  AxisY,
  AxisYLabels,
  buildLinePath,
  ChartTooltip,
  linearScale,
  niceTicks,
  thinLabelIndices,
  type PathPoint,
} from '@/components/charts/svg-primitives'
import { fmtCompact, fmtMoney } from '@/lib/financial-plan-format'
import type { CompareRun, ProjectionYear } from '@/services/financialPlan'

const H = 320
const PAD = { top: 20, right: 16, bottom: 28, left: 56 }

export type ValueMode = 'real' | 'nominal'

/** Tracks the container width (falls back to 720 where ResizeObserver reports nothing, e.g. jsdom). */
function useChartWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(720)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    setWidth(el.clientWidth || 720)
    const ro = new ResizeObserver(entries => {
      for (const e of entries) setWidth(Math.max(320, Math.floor(e.contentRect.width)))
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return { ref, width }
}

export function EmptyChart({ label = 'No projection data to chart yet.' }: { label?: string }) {
  return (
    <div role="status" className="py-10 text-center text-sm text-ink-muted">
      {label}
    </div>
  )
}

// ── Projection chart ──────────────────────────────────────────────────────────

const SERIES_ASSETS = '#60A5FA'
const SERIES_NET = '#22C55E'
const MARK_RETIRE = '#A78BFA'
const MARK_DEPLETE = '#EF4444'
const MARK_REQUIRED = '#F59E0B'

export interface ProjectionChartProps {
  years: ProjectionYear[]
  mode: ValueMode
  retirementAge: number
  depletionAge: number | null
  /** Required capital at retirement in the SELECTED mode; null hides the reference line. */
  requiredCapital: number | null
}

/**
 * Assets and net worth by age, with vertical markers at the retirement and
 * depletion ages and a horizontal required-capital reference line. Accessible:
 * role="img" with a summary label, arrow-key cursor + aria-live readout; the
 * ProjectionTable is the full textual alternative.
 */
export function ProjectionChart({ years, mode, retirementAge, depletionAge, requiredCapital }: ProjectionChartProps) {
  const { ref, width } = useChartWidth()
  const [cursor, setCursor] = useState<number | null>(null)

  const assetsOf = (y: ProjectionYear) => (mode === 'real' ? y.assetsEndReal : y.assetsEndNominal)
  const netOf = (y: ProjectionYear) => (mode === 'real' ? y.netWorthEndReal : y.netWorthEndNominal)

  const model = useMemo(() => {
    if (years.length === 0) return null
    const innerW = width - PAD.left - PAD.right
    const innerH = H - PAD.top - PAD.bottom
    const minAge = years[0].age
    const maxAge = years[years.length - 1].age
    const xScale = linearScale(minAge, maxAge === minAge ? minAge + 1 : maxAge, PAD.left, PAD.left + innerW)
    const vals = [
      ...years.map(y => (mode === 'real' ? y.assetsEndReal : y.assetsEndNominal)),
      ...years.map(y => (mode === 'real' ? y.netWorthEndReal : y.netWorthEndNominal)),
      ...(requiredCapital !== null ? [requiredCapital] : []),
    ]
    const ticks = niceTicks(Math.min(0, ...vals), Math.max(1, ...vals), 5)
    const yScale = linearScale(ticks[0], ticks[ticks.length - 1], PAD.top + innerH, PAD.top)
    const toPoints = (f: (y: ProjectionYear) => number): PathPoint[] =>
      years.map(y => ({ x: xScale(y.age), y: yScale(f(y)) }))
    return {
      innerH,
      xScale,
      yScale,
      yTicks: ticks.map(yScale),
      tickValues: ticks,
      assetsPath: buildLinePath(toPoints(y => (mode === 'real' ? y.assetsEndReal : y.assetsEndNominal))),
      netPath: buildLinePath(toPoints(y => (mode === 'real' ? y.netWorthEndReal : y.netWorthEndNominal))),
      xTicks: thinLabelIndices(years.length, 8).map(i => ({ x: xScale(years[i].age), label: String(years[i].age) })),
      minAge,
      maxAge,
    }
  }, [years, mode, requiredCapital, width])

  if (!model) return <EmptyChart />

  const last = years[years.length - 1]
  const summary =
    `Projected assets and net worth in ${mode} terms from age ${model.minAge} to ${model.maxAge}. ` +
    `Retirement at ${retirementAge}. ` +
    (depletionAge !== null ? `Assets are depleted at age ${depletionAge}. ` : 'Assets last through the planning horizon. ') +
    `Ending assets ${fmtMoney(assetsOf(last))}.`

  const active = cursor !== null ? years[cursor] : null
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'ArrowRight') { e.preventDefault(); setCursor(c => Math.min(years.length - 1, (c ?? -1) + 1)) }
    if (e.key === 'ArrowLeft') { e.preventDefault(); setCursor(c => Math.max(0, (c ?? years.length) - 1)) }
    if (e.key === 'Escape') setCursor(null)
  }
  const showRetire = retirementAge >= model.minAge && retirementAge <= model.maxAge
  const showDeplete = depletionAge !== null && depletionAge >= model.minAge && depletionAge <= model.maxAge

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-4 text-xs text-ink-muted" aria-hidden="true">
        <Legend color={SERIES_ASSETS} label="Assets" />
        <Legend color={SERIES_NET} label="Net worth" />
        {showRetire && <Legend color={MARK_RETIRE} label={`Retirement (${retirementAge})`} dashed />}
        {showDeplete && <Legend color={MARK_DEPLETE} label={`Depleted (${depletionAge})`} dashed />}
        {requiredCapital !== null && <Legend color={MARK_REQUIRED} label="Required capital" dashed />}
      </div>
      <div ref={ref} className="w-full">
        <svg
          width={width}
          height={H}
          viewBox={`0 0 ${width} ${H}`}
          role="img"
          tabIndex={0}
          aria-label={summary}
          data-testid="projection-chart"
          onKeyDown={onKeyDown}
          onMouseMove={e => {
            const rect = e.currentTarget.getBoundingClientRect()
            const mx = e.clientX - rect.left - PAD.left
            const step = years.length > 1 ? (width - PAD.left - PAD.right) / (years.length - 1) : 1
            setCursor(Math.max(0, Math.min(years.length - 1, Math.round(mx / step))))
          }}
          onMouseLeave={() => setCursor(null)}
          style={{ display: 'block', cursor: 'crosshair' }}
        >
          <AxisY ticks={model.yTicks} x1={PAD.left} x2={width - PAD.right} />
          <AxisYLabels ticks={model.yTicks} x={PAD.left - 6} values={model.tickValues} format={fmtCompact} />
          <AxisX ticks={model.xTicks} y={H - 8} />
          {requiredCapital !== null && (
            <line
              data-testid="required-capital-line"
              x1={PAD.left}
              x2={width - PAD.right}
              y1={model.yScale(requiredCapital)}
              y2={model.yScale(requiredCapital)}
              stroke={MARK_REQUIRED}
              strokeDasharray="6,4"
              strokeWidth={1.5}
            />
          )}
          {showRetire && (
            <line
              data-testid="retirement-marker"
              x1={model.xScale(retirementAge)}
              x2={model.xScale(retirementAge)}
              y1={PAD.top}
              y2={PAD.top + model.innerH}
              stroke={MARK_RETIRE}
              strokeDasharray="4,3"
              strokeWidth={1.5}
            />
          )}
          {showDeplete && (
            <line
              data-testid="depletion-marker"
              x1={model.xScale(depletionAge!)}
              x2={model.xScale(depletionAge!)}
              y1={PAD.top}
              y2={PAD.top + model.innerH}
              stroke={MARK_DEPLETE}
              strokeDasharray="4,3"
              strokeWidth={1.5}
            />
          )}
          <path data-testid="assets-line" d={model.assetsPath} fill="none" stroke={SERIES_ASSETS} strokeWidth={2.5} strokeLinejoin="round" />
          <path data-testid="networth-line" d={model.netPath} fill="none" stroke={SERIES_NET} strokeWidth={2} strokeLinejoin="round" />
          {active && (
            <>
              <line
                x1={model.xScale(active.age)}
                x2={model.xScale(active.age)}
                y1={PAD.top}
                y2={PAD.top + model.innerH}
                stroke="currentColor"
                strokeOpacity={0.25}
                strokeDasharray="4,3"
              />
              <ChartTooltip
                anchorX={model.xScale(active.age)}
                top={PAD.top}
                title={`Age ${active.age} (${active.year})`}
                containerWidth={width}
                rows={[
                  { label: 'Assets', value: fmtMoney(assetsOf(active)), color: SERIES_ASSETS },
                  { label: 'Net worth', value: fmtMoney(netOf(active)), color: SERIES_NET },
                ]}
              />
            </>
          )}
        </svg>
      </div>
      <p className="sr-only" aria-live="polite">
        {active ? `Age ${active.age}: assets ${fmtMoney(assetsOf(active))}, net worth ${fmtMoney(netOf(active))}` : ''}
      </p>
    </div>
  )
}

function Legend({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) {
  return (
    <span className="flex items-center gap-1.5">
      <span
        className="inline-block w-4"
        style={{ borderTop: `2px ${dashed ? 'dashed' : 'solid'} ${color}` }}
      />
      {label}
    </span>
  )
}

// ── Compare chart ─────────────────────────────────────────────────────────────

export const COMPARE_COLORS = ['#60A5FA', '#22C55E', '#F59E0B', '#A78BFA', '#F472B6', '#2DD4BF']

/**
 * One line per run (base + up to 5 scenarios) on shared axes, with legend
 * toggles (aria-pressed), assets in the selected real/nominal mode.
 */
export function CompareChart({ runs, mode }: { runs: CompareRun[]; mode: ValueMode }) {
  const { ref, width } = useChartWidth()
  const [hidden, setHidden] = useState<Set<number>>(new Set())

  const valueOf = (y: CompareRun['years'][number]) => (mode === 'real' ? y.assetsEndReal : y.assetsEndNominal)

  const model = useMemo(() => {
    const visible = runs.map((r, i) => ({ r, i })).filter(({ i }) => !hidden.has(i))
    const allYears = runs.flatMap(r => r.years)
    if (allYears.length === 0) return null
    const innerW = width - PAD.left - PAD.right
    const innerH = H - PAD.top - PAD.bottom
    const ages = allYears.map(y => y.age)
    const minAge = Math.min(...ages)
    const maxAge = Math.max(...ages)
    const xScale = linearScale(minAge, maxAge === minAge ? minAge + 1 : maxAge, PAD.left, PAD.left + innerW)
    const vals = (visible.length ? visible.flatMap(({ r }) => r.years) : allYears).map(y =>
      mode === 'real' ? y.assetsEndReal : y.assetsEndNominal,
    )
    const ticks = niceTicks(Math.min(0, ...vals), Math.max(1, ...vals), 5)
    const yScale = linearScale(ticks[0], ticks[ticks.length - 1], PAD.top + innerH, PAD.top)
    const sortedAges = Array.from(new Set(ages)).sort((a, b) => a - b)
    return {
      yTicks: ticks.map(yScale),
      tickValues: ticks,
      xTicks: thinLabelIndices(sortedAges.length, 8).map(i => ({ x: xScale(sortedAges[i]), label: String(sortedAges[i]) })),
      lines: runs.map((r, i) => ({
        i,
        label: r.label,
        d: buildLinePath(r.years.map(y => ({ x: xScale(y.age), y: yScale(mode === 'real' ? y.assetsEndReal : y.assetsEndNominal) }))),
      })),
    }
  }, [runs, mode, hidden, width])

  if (runs.length === 0 || !model) return <EmptyChart label="No runs to compare yet." />

  const toggle = (i: number) =>
    setHidden(prev => {
      const next = new Set(prev)
      if (next.has(i)) next.delete(i)
      else next.add(i)
      return next
    })

  const ending = runs
    .map(r => `${r.label}: ${fmtMoney(r.years.length ? valueOf(r.years[r.years.length - 1]) : null)}`)
    .join('; ')

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-3 text-xs" role="group" aria-label="Compare legend">
        {runs.map((r, i) => (
          <button
            key={`${r.label}-${i}`}
            type="button"
            aria-pressed={!hidden.has(i)}
            onClick={() => toggle(i)}
            className={cn('flex items-center gap-1.5 text-ink-muted hover:text-ink-primary', hidden.has(i) && 'opacity-40 line-through')}
          >
            <span className="inline-block w-3 h-0.5 rounded" style={{ backgroundColor: COMPARE_COLORS[i % COMPARE_COLORS.length] }} aria-hidden="true" />
            {r.label}
          </button>
        ))}
      </div>
      <div ref={ref} className="w-full">
        <svg
          width={width}
          height={H}
          viewBox={`0 0 ${width} ${H}`}
          role="img"
          aria-label={`Assets by age in ${mode} terms for ${runs.length} runs. Ending balances - ${ending}`}
          data-testid="compare-chart"
          style={{ display: 'block' }}
        >
          <AxisY ticks={model.yTicks} x1={PAD.left} x2={width - PAD.right} />
          <AxisYLabels ticks={model.yTicks} x={PAD.left - 6} values={model.tickValues} format={fmtCompact} />
          <AxisX ticks={model.xTicks} y={H - 8} />
          {model.lines.map(l => (
            <path
              key={l.i}
              data-testid={`compare-line-${l.i}`}
              d={l.d}
              fill="none"
              stroke={COMPARE_COLORS[l.i % COMPARE_COLORS.length]}
              strokeWidth={l.i === 0 ? 2.5 : 2}
              strokeLinejoin="round"
              opacity={hidden.has(l.i) ? 0 : 1}
            />
          ))}
        </svg>
      </div>
    </div>
  )
}
