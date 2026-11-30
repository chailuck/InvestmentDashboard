'use client'

import { useState } from 'react'
import toast from 'react-hot-toast'
import { Pencil, Plus, Receipt, Trash2 } from 'lucide-react'
import { useFpTemplateMutations, useFpTemplates } from '@/hooks/useFinancialPlan'
import type { ExpenseTemplate } from '@/services/financialPlan'
import { DEFAULT_EXPENSE_FORM, expenseToForm, toTemplateInput } from '@/lib/financial-plan-forms'
import { fmtMoney, fmtPercent } from '@/lib/financial-plan-format'
import { ConfirmDialog, EmptyBlock, FpErrorBanner, LoadingBlock } from './common'
import { ExpenseFormModal } from './ExpenseFormModal'

export function describeSchedule(e: Pick<ExpenseTemplate, 'kind' | 'startYear' | 'endYear' | 'frequency' | 'intervalYears'>): string {
  if (e.kind === 'one_time') return `One-time in ${e.startYear}`
  const freq = e.frequency === 'every_n_years' ? `every ${e.intervalYears} years` : (e.frequency ?? '')
  return `${freq} ${e.startYear}-${e.endYear}`.trim()
}

type Dialog = { kind: 'create' } | { kind: 'edit'; t: ExpenseTemplate } | { kind: 'delete'; t: ExpenseTemplate } | null

/** Future-expense library (templates). Plans copy these as snapshots. */
export function ExpenseLibrary() {
  const q = useFpTemplates()
  const m = useFpTemplateMutations()
  const [dialog, setDialog] = useState<Dialog>(null)
  const close = () => { setDialog(null); m.create.reset(); m.update.reset(); m.remove.reset() }
  const items = q.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-xl font-bold text-ink-primary flex items-center gap-2">
            <Receipt className="w-5 h-5 text-brand-400" aria-hidden="true" />
            Future Expenses
          </h1>
          <p className="text-xs text-ink-muted mt-0.5">
            A reusable library. Adding one to a plan copies a snapshot, so later edits here never silently change a plan.
          </p>
        </div>
        <button type="button" onClick={() => setDialog({ kind: 'create' })} className="btn-primary text-xs px-3 py-1.5">
          <Plus className="w-3.5 h-3.5" aria-hidden="true" /> New expense
        </button>
      </div>

      {q.isLoading ? (
        <LoadingBlock label="Loading expenses..." />
      ) : q.isError ? (
        <FpErrorBanner error={q.error} onRetry={() => q.refetch()} />
      ) : items.length === 0 ? (
        <EmptyBlock>No future expenses yet. Add things like tuition, a car or a home renovation.</EmptyBlock>
      ) : (
        <div className="card overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Future expense library</caption>
            <thead>
              <tr>
                <th scope="col">Name</th><th scope="col">Category</th><th scope="col">Schedule</th>
                <th scope="col" className="text-right">Amount</th><th scope="col" className="text-right">Real growth</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {items.map(t => (
                <tr key={t.id}>
                  <td>{t.name}</td>
                  <td className="capitalize">{t.category}</td>
                  <td>{describeSchedule(t)}</td>
                  <td className="text-right tabular-nums">{fmtMoney(t.amount)}</td>
                  <td className="text-right tabular-nums">{fmtPercent(t.realGrowthRate)}</td>
                  <td className="text-right whitespace-nowrap">
                    <button type="button" className="btn-icon" aria-label={`Edit ${t.name}`} onClick={() => setDialog({ kind: 'edit', t })}>
                      <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button type="button" className="btn-icon" aria-label={`Delete ${t.name}`} onClick={() => setDialog({ kind: 'delete', t })}>
                      <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {dialog?.kind === 'create' && (
        <ExpenseFormModal
          title="New expense" initial={DEFAULT_EXPENSE_FORM} busy={m.create.isPending} error={m.create.error} onClose={close}
          onSubmit={async p => { await m.create.mutateAsync(toTemplateInput(p)); toast.success('Expense added'); close() }}
        />
      )}
      {dialog?.kind === 'edit' && (
        <ExpenseFormModal
          title="Edit expense" initial={expenseToForm(dialog.t)} busy={m.update.isPending} error={m.update.error} onClose={close}
          onSubmit={async p => { await m.update.mutateAsync({ id: dialog.t.id, input: toTemplateInput(p) }); toast.success('Expense updated'); close() }}
        />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog
          title="Delete expense"
          message={<>Delete <strong>{dialog.t.name}</strong> from the library? Plans that already copied it keep their snapshot.</>}
          busy={m.remove.isPending} error={m.remove.error} onClose={close}
          onConfirm={async () => {
            try { await m.remove.mutateAsync(dialog.t.id); toast.success('Expense deleted'); close() } catch { /* shown via error */ }
          }}
        />
      )}
    </div>
  )
}
