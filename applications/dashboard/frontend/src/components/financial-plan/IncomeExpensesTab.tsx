'use client'

import { useMemo, useState, type FormEvent } from 'react'
import toast from 'react-hot-toast'
import { Copy, Library, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react'
import {
  useFpExpenseMutations, useFpExpenses, useFpPlans, useFpStreamMutations, useFpStreams, useFpTemplates,
} from '@/hooks/useFinancialPlan'
import type { ExpenseTemplate, IncomeStream, PlanDetail, PlanExpense } from '@/services/financialPlan'
import {
  DEFAULT_EXPENSE_FORM, DEFAULT_STREAM_FORM, expenseToForm, streamToForm, validateExpenseForm, validateStreamForm,
  type FormErrors, type StreamFormState,
} from '@/lib/financial-plan-forms'
import { fmtMoney, fmtPercent } from '@/lib/financial-plan-format'
import {
  ConfirmDialog, EmptyBlock, FormActions, FpErrorBanner, LoadingBlock, Modal, NumberField, SelectField, TextField,
} from './common'
import { ExpenseFormModal } from './ExpenseFormModal'
import { describeSchedule } from './ExpenseLibrary'

/** Income & Expenses tab: income streams + plan expense snapshots. */
export function IncomeExpensesTab({ planId, plan }: { planId: string; plan: PlanDetail }) {
  return (
    <div className="space-y-6">
      <IncomeStreamsSection planId={planId} plan={plan} />
      <PlanExpensesSection planId={planId} />
    </div>
  )
}

// ── Income streams ────────────────────────────────────────────────────────────

type StreamDialog = { kind: 'create' } | { kind: 'edit'; s: IncomeStream } | { kind: 'delete'; s: IncomeStream } | null

export function describeStreamEnd(s: Pick<IncomeStream, 'endMode' | 'endAge'>): string {
  if (s.endMode === 'age') return `until age ${s.endAge}`
  return s.endMode === 'lifespan' ? 'until end of plan' : 'until retirement'
}

function IncomeStreamsSection({ planId, plan }: { planId: string; plan: PlanDetail }) {
  const q = useFpStreams(planId)
  const m = useFpStreamMutations(planId)
  const [dialog, setDialog] = useState<StreamDialog>(null)
  const close = () => { setDialog(null); m.create.reset(); m.update.reset(); m.remove.reset() }
  const streams = q.data ?? []

  return (
    <section aria-labelledby="fp-income" className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="fp-income" className="text-sm font-semibold text-ink-primary">Income streams</h2>
        <button type="button" className="btn-primary text-xs px-3 py-1.5" onClick={() => setDialog({ kind: 'create' })}>
          <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add income
        </button>
      </div>
      {q.isLoading ? (
        <LoadingBlock label="Loading income..." />
      ) : q.isError ? (
        <FpErrorBanner error={q.error} onRetry={() => q.refetch()} />
      ) : streams.length === 0 ? (
        <EmptyBlock>No income streams yet (salary, pension, rental...).</EmptyBlock>
      ) : (
        <div className="card overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Income streams</caption>
            <thead>
              <tr>
                <th scope="col">Name</th><th scope="col" className="text-right">Monthly</th><th scope="col">Starts</th>
                <th scope="col">Ends</th><th scope="col" className="text-right">Real growth</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {streams.map(s => (
                <tr key={s.id}>
                  <td>{s.name}</td>
                  <td className="text-right tabular-nums">{fmtMoney(s.amountMonthly)}</td>
                  <td>{s.startAge != null ? `age ${s.startAge}` : 'now'}</td>
                  <td>{describeStreamEnd(s)}</td>
                  <td className="text-right tabular-nums">{fmtPercent(s.realGrowthRate)}</td>
                  <td className="text-right whitespace-nowrap">
                    <button type="button" className="btn-icon" aria-label={`Edit ${s.name}`} onClick={() => setDialog({ kind: 'edit', s })}>
                      <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button type="button" className="btn-icon" aria-label={`Delete ${s.name}`} onClick={() => setDialog({ kind: 'delete', s })}>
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
        <StreamFormModal title="Add income" initial={DEFAULT_STREAM_FORM} busy={m.create.isPending} error={m.create.error} onClose={close}
          onSubmit={async p => { await m.create.mutateAsync(p); toast.success('Income added'); close() }} />
      )}
      {dialog?.kind === 'edit' && (
        <StreamFormModal title="Edit income" initial={streamToForm(dialog.s)} busy={m.update.isPending} error={m.update.error} onClose={close}
          onSubmit={async p => { await m.update.mutateAsync({ id: dialog.s.id, input: p }); toast.success('Income updated'); close() }} />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog title="Delete income" message={<>Delete <strong>{dialog.s.name}</strong>?</>}
          busy={m.remove.isPending} error={m.remove.error} onClose={close}
          onConfirm={async () => { try { await m.remove.mutateAsync(dialog.s.id); toast.success('Income deleted'); close() } catch { /* shown */ } }} />
      )}
      <span className="sr-only">Retirement age {plan.retirementAge}, lifespan {plan.lifespanAge}</span>
    </section>
  )
}

export function StreamFormModal({
  title, initial, busy, error, onClose, onSubmit,
}: {
  title: string
  initial: StreamFormState
  busy: boolean
  error: unknown
  onClose: () => void
  onSubmit: (payload: NonNullable<ReturnType<typeof validateStreamForm>['payload']>) => Promise<void>
}) {
  const [form, setForm] = useState<StreamFormState>(initial)
  const [errors, setErrors] = useState<FormErrors>({})
  const set = <K extends keyof StreamFormState>(k: K, v: StreamFormState[K]) => setForm(f => ({ ...f, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const { errors: errs, payload } = validateStreamForm(form)
    setErrors(errs)
    if (!payload) return
    try { await onSubmit(payload) } catch { /* surfaced via `error` */ }
  }

  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-3">
        <TextField label="Name" value={form.name} onChange={v => set('name', v)} error={errors.name} maxLength={255} required />
        <div className="grid grid-cols-2 gap-3">
          <NumberField label="Monthly amount (THB)" value={form.amountMonthly} onChange={v => set('amountMonthly', v)} error={errors.amountMonthly}
            hint="In today's money" />
          <NumberField label="Real growth (% per year)" value={form.growthPct} onChange={v => set('growthPct', v)} error={errors.growthPct} />
          <NumberField label="Starts at age" value={form.startAge} onChange={v => set('startAge', v)} error={errors.startAge} hint="Blank means now" />
          <SelectField
            label="Ends" value={form.endMode} onChange={v => set('endMode', v)}
            options={[
              { value: 'retirement', label: 'At retirement' },
              { value: 'age', label: 'At a specific age' },
              { value: 'lifespan', label: 'At end of plan' },
            ]}
          />
          {form.endMode === 'age' && (
            <NumberField label="End age" value={form.endAge} onChange={v => set('endAge', v)} error={errors.endAge} />
          )}
        </div>
        <FpErrorBanner error={error} />
        <FormActions busy={busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}

// ── Plan expenses ─────────────────────────────────────────────────────────────

type ExpDialog =
  | { kind: 'create' }
  | { kind: 'edit'; e: PlanExpense }
  | { kind: 'delete'; e: PlanExpense }
  | { kind: 'library' }
  | { kind: 'copy' }
  | { kind: 'resync'; e: PlanExpense }
  | null

function PlanExpensesSection({ planId }: { planId: string }) {
  const q = useFpExpenses(planId)
  const templatesQ = useFpTemplates()
  const m = useFpExpenseMutations(planId)
  const [dialog, setDialog] = useState<ExpDialog>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const close = () => {
    setDialog(null)
    m.create.reset(); m.update.reset(); m.remove.reset(); m.fromTemplate.reset(); m.copyFromPlan.reset(); m.resync.reset()
  }
  const expenses = q.data ?? []

  const toggleEnabled = async (e: PlanExpense) => {
    setActionError(null)
    const form = expenseToForm(e)
    form.enabled = !e.enabled
    const { payload } = validateExpenseForm(form)
    if (!payload) return
    try {
      await m.update.mutateAsync({ id: e.id, input: payload })
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <section aria-labelledby="fp-expenses" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="fp-expenses" className="text-sm font-semibold text-ink-primary">Future expenses</h2>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-primary text-xs px-3 py-1.5" onClick={() => setDialog({ kind: 'create' })}>
            <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add expense
          </button>
          <button type="button" className="btn-ghost text-xs px-3 py-1.5 border border-border/50" onClick={() => setDialog({ kind: 'library' })}>
            <Library className="w-3.5 h-3.5" aria-hidden="true" /> Add from library
          </button>
          <button type="button" className="btn-ghost text-xs px-3 py-1.5 border border-border/50" onClick={() => setDialog({ kind: 'copy' })}>
            <Copy className="w-3.5 h-3.5" aria-hidden="true" /> Copy from another plan
          </button>
        </div>
      </div>

      <FpErrorBanner error={actionError} />

      {q.isLoading ? (
        <LoadingBlock label="Loading expenses..." />
      ) : q.isError ? (
        <FpErrorBanner error={q.error} onRetry={() => q.refetch()} />
      ) : expenses.length === 0 ? (
        <EmptyBlock>No future expenses in this plan yet.</EmptyBlock>
      ) : (
        <div className="card overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Plan future expenses</caption>
            <thead>
              <tr>
                <th scope="col">Name</th><th scope="col">Schedule</th><th scope="col" className="text-right">Amount</th>
                <th scope="col">Include</th><th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {expenses.map(e => (
                <tr key={e.id} className={e.enabled ? undefined : 'opacity-60'}>
                  <td>
                    {e.name}
                    {e.outOfSync && <span className="badge-neutral ml-2 text-amber-300">Library changed</span>}
                  </td>
                  <td>{describeSchedule(e)}</td>
                  <td className="text-right tabular-nums">{fmtMoney(e.amount)}</td>
                  <td>
                    <input type="checkbox" checked={e.enabled} onChange={() => toggleEnabled(e)} aria-label={`Include ${e.name} in projections`} />
                  </td>
                  <td className="text-right whitespace-nowrap">
                    {e.sourceExpenseId && e.outOfSync && (
                      <button type="button" className="btn-icon" aria-label={`Resync ${e.name} from library`} onClick={() => setDialog({ kind: 'resync', e })}>
                        <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                      </button>
                    )}
                    <button type="button" className="btn-icon" aria-label={`Edit ${e.name}`} onClick={() => setDialog({ kind: 'edit', e })}>
                      <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button type="button" className="btn-icon" aria-label={`Delete ${e.name}`} onClick={() => setDialog({ kind: 'delete', e })}>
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
        <ExpenseFormModal title="Add expense" initial={DEFAULT_EXPENSE_FORM} showEnabled busy={m.create.isPending} error={m.create.error} onClose={close}
          onSubmit={async p => { await m.create.mutateAsync(p); toast.success('Expense added'); close() }} />
      )}
      {dialog?.kind === 'edit' && (
        <ExpenseFormModal title="Edit expense" initial={expenseToForm(dialog.e)} showEnabled busy={m.update.isPending} error={m.update.error} onClose={close}
          onSubmit={async p => { await m.update.mutateAsync({ id: dialog.e.id, input: p }); toast.success('Expense updated'); close() }} />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog title="Delete expense" message={<>Remove <strong>{dialog.e.name}</strong> from this plan?</>}
          busy={m.remove.isPending} error={m.remove.error} onClose={close}
          onConfirm={async () => { try { await m.remove.mutateAsync(dialog.e.id); toast.success('Expense deleted'); close() } catch { /* shown */ } }} />
      )}
      {dialog?.kind === 'library' && (
        <LibraryPickerDialog
          templates={templatesQ.data?.items ?? []} loading={templatesQ.isLoading} loadError={templatesQ.error}
          busy={m.fromTemplate.isPending} error={m.fromTemplate.error} onClose={close}
          onPick={async id => { await m.fromTemplate.mutateAsync(id); toast.success('Expense copied into the plan'); close() }}
        />
      )}
      {dialog?.kind === 'copy' && (
        <CopyFromPlanDialog
          planId={planId} busy={m.copyFromPlan.isPending} error={m.copyFromPlan.error} onClose={close}
          onCopy={async sourcePlanId => {
            const r = await m.copyFromPlan.mutateAsync({ sourcePlanId })
            toast.success(`Copied ${r.created}, skipped ${r.skipped}`)
            close()
          }}
        />
      )}
      {dialog?.kind === 'resync' && (
        <ResyncDialog
          expense={dialog.e}
          template={templatesQ.data?.items.find(t => t.id === dialog.e.sourceExpenseId)}
          busy={m.resync.isPending} error={m.resync.error} onClose={close}
          onConfirm={async () => { try { await m.resync.mutateAsync(dialog.e.id); toast.success('Expense resynced'); close() } catch { /* shown */ } }}
        />
      )}
    </section>
  )
}

export function LibraryPickerDialog({
  templates, loading, loadError, busy, error, onClose, onPick,
}: {
  templates: ExpenseTemplate[]
  loading: boolean
  loadError: unknown
  busy: boolean
  error: unknown
  onClose: () => void
  onPick: (id: string) => Promise<void>
}) {
  return (
    <Modal title="Add from library" onClose={onClose}>
      {loading ? (
        <LoadingBlock />
      ) : loadError ? (
        <FpErrorBanner error={loadError} />
      ) : templates.length === 0 ? (
        <p className="text-xs text-ink-muted">The library is empty. Create templates under Future Expenses.</p>
      ) : (
        <ul className="divide-y divide-border/30">
          {templates.map(t => (
            <li key={t.id} className="flex items-center justify-between gap-3 py-2">
              <div className="text-xs">
                <p className="text-ink-primary font-medium">{t.name}</p>
                <p className="text-ink-muted">{describeSchedule(t)} - {fmtMoney(t.amount)}</p>
              </div>
              <button
                type="button" className="btn-ghost text-xs px-3 py-1 border border-border/50" disabled={busy}
                aria-label={`Add ${t.name} to plan`}
                onClick={() => { void onPick(t.id).catch(() => undefined) }}
              >
                Add
              </button>
            </li>
          ))}
        </ul>
      )}
      <FpErrorBanner error={error} />
    </Modal>
  )
}

export function CopyFromPlanDialog({
  planId, busy, error, onClose, onCopy,
}: { planId: string; busy: boolean; error: unknown; onClose: () => void; onCopy: (sourcePlanId: string) => Promise<void> }) {
  const plansQ = useFpPlans()
  const others = useMemo(() => (plansQ.data?.items ?? []).filter(p => p.id !== planId), [plansQ.data, planId])
  const [sourceId, setSourceId] = useState('')
  const selected = sourceId || others[0]?.id || ''

  return (
    <Modal title="Copy expenses from another plan" onClose={onClose}>
      {plansQ.isLoading ? (
        <LoadingBlock />
      ) : plansQ.isError ? (
        <FpErrorBanner error={plansQ.error} />
      ) : others.length === 0 ? (
        <p className="text-xs text-ink-muted">You have no other plans to copy from.</p>
      ) : (
        <form
          noValidate
          className="space-y-3"
          onSubmit={e => { e.preventDefault(); void onCopy(selected).catch(() => undefined) }}
        >
          <SelectField label="Source plan" value={selected} onChange={setSourceId}
            options={others.map(p => ({ value: p.id, label: p.name }))} />
          <p className="text-[11px] text-ink-muted">All expenses are copied as snapshots; ones already present are skipped.</p>
          <FpErrorBanner error={error} />
          <FormActions busy={busy} submitLabel="Copy expenses" onCancel={onClose} />
        </form>
      )}
    </Modal>
  )
}

const RESYNC_FIELDS: { key: keyof ExpenseTemplate; label: string; fmt?: (v: unknown) => string }[] = [
  { key: 'name', label: 'Name' },
  { key: 'category', label: 'Category' },
  { key: 'amount', label: 'Amount', fmt: fmtMoney },
  { key: 'kind', label: 'Type' },
  { key: 'startYear', label: 'Start year' },
  { key: 'endYear', label: 'End year' },
  { key: 'frequency', label: 'Frequency' },
  { key: 'intervalYears', label: 'Interval (years)' },
  { key: 'realGrowthRate', label: 'Real growth', fmt: fmtPercent },
  { key: 'note', label: 'Note' },
]

/** Shows plan-snapshot vs library values; resync overwrites the snapshot. */
export function ResyncDialog({
  expense, template, busy, error, onClose, onConfirm,
}: {
  expense: PlanExpense
  template: ExpenseTemplate | undefined
  busy: boolean
  error: unknown
  onClose: () => void
  onConfirm: () => void
}) {
  const show = (v: unknown, fmt?: (v: unknown) => string) => (v === null || v === undefined || v === '' ? '-' : fmt ? fmt(v) : String(v))
  const rows = template
    ? RESYNC_FIELDS.filter(f => expense[f.key] !== template[f.key])
    : []
  return (
    <Modal title={`Resync "${expense.name}"`} onClose={onClose} wide>
      <p className="text-xs text-ink-secondary">
        The library entry changed after this plan copied it. Resyncing replaces this plan&apos;s values with the library&apos;s.
      </p>
      {template ? (
        rows.length === 0 ? (
          <p className="text-xs text-ink-muted">No visible differences.</p>
        ) : (
          <table className="data-table">
            <caption className="sr-only">Differences between plan snapshot and library</caption>
            <thead><tr><th scope="col">Field</th><th scope="col">In this plan</th><th scope="col">In library</th></tr></thead>
            <tbody>
              {rows.map(f => (
                <tr key={f.key}>
                  <th scope="row" className="text-left font-medium">{f.label}</th>
                  <td>{show(expense[f.key], f.fmt)}</td>
                  <td>{show(template[f.key], f.fmt)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      ) : (
        <p className="text-xs text-ink-muted">The library entry could not be loaded; resync will still use its latest values.</p>
      )}
      <FpErrorBanner error={error} />
      <div className="flex justify-end gap-2">
        <button type="button" className="btn-ghost text-sm px-4 py-1.5" onClick={onClose}>Cancel</button>
        <button type="button" className="btn-primary text-sm px-4 py-1.5" disabled={busy} onClick={onConfirm}>Resync from library</button>
      </div>
    </Modal>
  )
}
