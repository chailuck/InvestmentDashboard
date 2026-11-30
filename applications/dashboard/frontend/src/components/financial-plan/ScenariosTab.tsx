'use client'

import { useState } from 'react'
import toast from 'react-hot-toast'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useFpItems, useFpScenarioMutations, useFpScenarios } from '@/hooks/useFinancialPlan'
import type { Scenario } from '@/services/financialPlan'
import { summarizeOverrides } from '@/lib/financial-plan-overrides'
import { ConfirmDialog, EmptyBlock, FpErrorBanner, LoadingBlock } from './common'
import { ComparePanel } from './ComparePanel'
import { ScenarioEditor } from './ScenarioEditor'
import { SolverPanel } from './SolverPanel'

type Dialog = { kind: 'create' } | { kind: 'edit'; s: Scenario } | { kind: 'delete'; s: Scenario } | null

/** Scenarios & Compare tab: scenario list/editor, side-by-side compare, solvers. */
export function ScenariosTab({ planId }: { planId: string }) {
  const q = useFpScenarios(planId)
  const itemsQ = useFpItems(planId)
  const m = useFpScenarioMutations(planId)
  const [dialog, setDialog] = useState<Dialog>(null)
  const close = () => { setDialog(null); m.remove.reset() }
  const scenarios = q.data ?? []

  return (
    <div className="space-y-6">
      <section aria-labelledby="fp-scenarios" className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 id="fp-scenarios" className="text-sm font-semibold text-ink-primary">Scenarios</h2>
          <button type="button" className="btn-primary text-xs px-3 py-1.5" onClick={() => setDialog({ kind: 'create' })}>
            <Plus className="w-3.5 h-3.5" aria-hidden="true" /> New scenario
          </button>
        </div>
        {q.isLoading ? (
          <LoadingBlock label="Loading scenarios..." />
        ) : q.isError ? (
          <FpErrorBanner error={q.error} onRetry={() => q.refetch()} />
        ) : scenarios.length === 0 ? (
          <EmptyBlock>No scenarios yet. A scenario overrides a few assumptions so you can compare it with the base plan.</EmptyBlock>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {scenarios.map(s => (
              <li key={s.id} className="card p-4 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold text-ink-primary">{s.name}</p>
                    {s.description && <p className="text-xs text-ink-muted">{s.description}</p>}
                  </div>
                  <div className="whitespace-nowrap">
                    <button type="button" className="btn-icon" aria-label={`Edit ${s.name}`} onClick={() => setDialog({ kind: 'edit', s })}>
                      <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button type="button" className="btn-icon" aria-label={`Delete ${s.name}`} onClick={() => setDialog({ kind: 'delete', s })}>
                      <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1">
                  {summarizeOverrides(s.overrides).map(l => <span key={l} className="badge-neutral">{l}</span>)}
                </div>
                {s.hasMissingItemRefs && (
                  <p role="note" className="text-[11px] text-amber-300">
                    Refers to an asset or liability that was deleted; those overrides are ignored.
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <ComparePanel planId={planId} scenarios={scenarios} />
      <SolverPanel planId={planId} scenarios={scenarios} />

      {dialog?.kind === 'create' && <ScenarioEditor planId={planId} items={itemsQ.data ?? []} onClose={close} />}
      {dialog?.kind === 'edit' && <ScenarioEditor planId={planId} items={itemsQ.data ?? []} scenario={dialog.s} onClose={close} />}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog
          title="Delete scenario" message={<>Delete <strong>{dialog.s.name}</strong>?</>}
          busy={m.remove.isPending} error={m.remove.error} onClose={close}
          onConfirm={async () => { try { await m.remove.mutateAsync(dialog.s.id); toast.success('Scenario deleted'); close() } catch { /* shown */ } }}
        />
      )}
    </div>
  )
}
