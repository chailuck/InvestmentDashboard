'use client'

import { useCallback, useRef, type KeyboardEvent } from 'react'
import Link from 'next/link'
import { usePathname, useRouter, useSearchParams } from 'next/navigation'
import { ArrowLeft } from 'lucide-react'
import { useFpPlan } from '@/hooks/useFinancialPlan'
import { cn } from '@/lib/utils'
import { FpErrorBanner, LoadingBlock } from './common'
import { AssumptionsTab } from './AssumptionsTab'
import { AssetsTab } from './AssetsTab'
import { IncomeExpensesTab } from './IncomeExpensesTab'
import { ProjectionTab } from './ProjectionTab'
import { ScenariosTab } from './ScenariosTab'

export const PLAN_TABS = [
  { id: 'assumptions', label: 'Assumptions & Target' },
  { id: 'assets', label: 'Assets & Liabilities' },
  { id: 'income-expenses', label: 'Income & Expenses' },
  { id: 'projection', label: 'Projection' },
  { id: 'scenarios', label: 'Scenarios & Compare' },
] as const

export type PlanTabId = (typeof PLAN_TABS)[number]['id']

export function parseTab(value: string | null): PlanTabId {
  return PLAN_TABS.find(t => t.id === value)?.id ?? 'assumptions'
}

/** Tabbed plan workspace; the active tab lives in the `?tab=` query string. */
export function PlanWorkspace({ planId }: { planId: string }) {
  const router = useRouter()
  const pathname = usePathname()
  const searchParams = useSearchParams()
  const tab = parseTab(searchParams.get('tab'))
  const planQ = useFpPlan(planId)
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({})

  const select = useCallback(
    (id: PlanTabId) => {
      const sp = new URLSearchParams(searchParams.toString())
      sp.set('tab', id)
      router.replace(`${pathname}?${sp.toString()}`)
    },
    [pathname, router, searchParams],
  )

  const onKeyDown = (e: KeyboardEvent, idx: number) => {
    let next = idx
    if (e.key === 'ArrowRight') next = (idx + 1) % PLAN_TABS.length
    else if (e.key === 'ArrowLeft') next = (idx - 1 + PLAN_TABS.length) % PLAN_TABS.length
    else if (e.key === 'Home') next = 0
    else if (e.key === 'End') next = PLAN_TABS.length - 1
    else return
    e.preventDefault()
    select(PLAN_TABS[next].id)
    tabRefs.current[PLAN_TABS[next].id]?.focus()
  }

  if (planQ.isLoading) return <LoadingBlock label="Loading plan..." />
  if (planQ.isError || !planQ.data) {
    return (
      <div className="space-y-3">
        <Link href="/financial-plan/plans" className="text-xs text-brand-400 flex items-center gap-1">
          <ArrowLeft className="w-3 h-3" aria-hidden="true" /> All plans
        </Link>
        <FpErrorBanner error={planQ.error} onRetry={() => planQ.refetch()} />
      </div>
    )
  }
  const plan = planQ.data

  return (
    <div className="space-y-4">
      <div>
        <Link href="/financial-plan/plans" className="text-xs text-brand-400 flex items-center gap-1 mb-1">
          <ArrowLeft className="w-3 h-3" aria-hidden="true" /> All plans
        </Link>
        <h1 className="text-xl font-bold text-ink-primary">{plan.name}</h1>
        <p className="text-xs text-ink-muted mt-0.5">
          {plan.counts.items} assets/liabilities - {plan.counts.streams} income streams - {plan.counts.expenses} future
          expenses - {plan.counts.scenarios} scenarios
        </p>
      </div>

      <div role="tablist" aria-label="Plan sections" className="flex gap-1 overflow-x-auto border-b border-border/50">
        {PLAN_TABS.map((t, i) => {
          const selected = t.id === tab
          return (
            <button
              key={t.id}
              ref={el => { tabRefs.current[t.id] = el }}
              role="tab"
              id={`fp-tab-${t.id}`}
              aria-selected={selected}
              aria-controls={`fp-panel-${t.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => select(t.id)}
              onKeyDown={e => onKeyDown(e, i)}
              className={cn(
                'px-3 py-2 text-sm font-medium whitespace-nowrap border-b-2 -mb-px transition-colors',
                selected ? 'border-brand-500 text-brand-400' : 'border-transparent text-ink-muted hover:text-ink-primary',
              )}
            >
              {t.label}
            </button>
          )
        })}
      </div>

      <div role="tabpanel" id={`fp-panel-${tab}`} aria-labelledby={`fp-tab-${tab}`} tabIndex={0}>
        {tab === 'assumptions' && <AssumptionsTab plan={plan} onReload={() => planQ.refetch()} />}
        {tab === 'assets' && <AssetsTab planId={planId} />}
        {tab === 'income-expenses' && <IncomeExpensesTab planId={planId} plan={plan} />}
        {tab === 'projection' && <ProjectionTab planId={planId} />}
        {tab === 'scenarios' && <ScenariosTab planId={planId} />}
      </div>
    </div>
  )
}
