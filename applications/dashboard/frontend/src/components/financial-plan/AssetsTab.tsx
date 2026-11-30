'use client'

import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Download, Pencil, Plus, RefreshCw, Snowflake, Sun, Trash2 } from 'lucide-react'
import {
  useFpItemMutations, useFpItems, useFpTypeRules, useFpTypeRulesMutation,
} from '@/hooks/useFinancialPlan'
import { trackingService } from '@/services/tracking'
import type { PlanItem, TypeRule } from '@/services/financialPlan'
import {
  DEFAULT_ITEM_FORM, itemToForm, validateItemForm, type FormErrors, type IncludeChoice, type ItemFormState,
} from '@/lib/financial-plan-forms'
import { fmtMoney, fmtPercent } from '@/lib/financial-plan-format'
import {
  CheckboxField, ConfirmDialog, EmptyBlock, FormActions, FpErrorBanner, LoadingBlock, Modal, NumberField, SelectField,
  TextField,
} from './common'

/** "Live 2026-Q3", "Frozen 2026-06-30", "Manual", "Cache" badge text. */
export function valueSourceLabel(item: Pick<PlanItem, 'valueSource' | 'asOf' | 'frozenAsOf'>): string {
  switch (item.valueSource) {
    case 'live': return item.asOf ? `Live ${item.asOf}` : 'Live'
    case 'frozen': return `Frozen ${item.frozenAsOf ?? item.asOf ?? ''}`.trim()
    case 'cache': return 'Cache'
    default: return 'Manual'
  }
}

type Dialog =
  | { kind: 'create' }
  | { kind: 'edit'; item: PlanItem }
  | { kind: 'delete'; item: PlanItem }
  | { kind: 'import' }
  | null

/** Assets & Liabilities tab: items table, tracking-set import, type include/exclude rules. */
export function AssetsTab({ planId }: { planId: string }) {
  const itemsQ = useFpItems(planId)
  const rulesQ = useFpTypeRules(planId)
  const m = useFpItemMutations(planId)
  const [dialog, setDialog] = useState<Dialog>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const close = () => { setDialog(null); m.create.reset(); m.update.reset(); m.remove.reset(); m.importSet.reset() }

  const items = useMemo(() => itemsQ.data ?? [], [itemsQ.data])
  const totals = useMemo(() => {
    let assets = 0
    let liabilities = 0
    for (const i of items) {
      if (!i.included) continue
      if (i.kind === 'asset') assets += i.effectiveAmount
      else liabilities += i.effectiveAmount
    }
    return { assets, liabilities, net: assets - liabilities }
  }, [items])
  const hasLinked = items.some(i => i.trackingItemId)

  const run = async (fn: () => Promise<unknown>, okMsg?: string) => {
    setActionError(null)
    try {
      await fn()
      if (okMsg) toast.success(okMsg)
    } catch (e) {
      setActionError(e)
    }
  }

  const toggleInclude = (item: PlanItem) => {
    const form = itemToForm(item)
    form.include = item.included ? 'exclude' : 'include'
    const { payload } = validateItemForm(form)
    if (payload) void run(() => m.update.mutateAsync({ id: item.id, input: payload }))
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn-primary text-xs px-3 py-1.5" onClick={() => setDialog({ kind: 'create' })}>
          <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add item
        </button>
        <button type="button" className="btn-ghost text-xs px-3 py-1.5 border border-border/50" onClick={() => setDialog({ kind: 'import' })}>
          <Download className="w-3.5 h-3.5" aria-hidden="true" /> Import from tracking set
        </button>
        <button
          type="button"
          className="btn-ghost text-xs px-3 py-1.5 border border-border/50"
          disabled={!hasLinked || m.refresh.isPending}
          onClick={() => run(async () => { const r = await m.refresh.mutateAsync(); toast.success(`Refreshed ${r.updated} item(s)`) })}
        >
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh values
        </button>
      </div>

      <FpErrorBanner error={actionError} />

      {itemsQ.isLoading ? (
        <LoadingBlock label="Loading assets and liabilities..." />
      ) : itemsQ.isError ? (
        <FpErrorBanner error={itemsQ.error} onRetry={() => itemsQ.refetch()} />
      ) : items.length === 0 ? (
        <EmptyBlock>No assets or liabilities yet. Add one manually or import a tracking set.</EmptyBlock>
      ) : (
        <div className="card overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Assets and liabilities</caption>
            <thead>
              <tr>
                <th scope="col">Name</th><th scope="col">Kind</th><th scope="col">Type</th>
                <th scope="col" className="text-right">Amount</th><th scope="col">Rate</th>
                <th scope="col">Source</th><th scope="col">Included</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {items.map(i => (
                <tr key={i.id} className={i.included ? undefined : 'opacity-60'}>
                  <td>
                    {i.name}
                    {i.linkBroken && <span className="badge-loss ml-2">Link broken</span>}
                  </td>
                  <td className="capitalize">{i.kind}</td>
                  <td>
                    {i.itemType?.label ?? '-'}
                    {!i.included && <span className="badge-neutral ml-2">excluded</span>}
                  </td>
                  <td className="text-right tabular-nums">{fmtMoney(i.effectiveAmount)}</td>
                  <td className="tabular-nums">{fmtPercent(i.kind === 'asset' ? i.returnRate : i.interestRate)}</td>
                  <td><span className="badge-neutral">{valueSourceLabel(i)}</span></td>
                  <td>
                    <input
                      type="checkbox"
                      checked={i.included}
                      onChange={() => toggleInclude(i)}
                      aria-label={`Include ${i.name} in projections`}
                    />
                  </td>
                  <td className="text-right whitespace-nowrap">
                    {i.trackingItemId && (
                      i.isFrozen ? (
                        <button type="button" className="btn-icon" aria-label={`Unfreeze ${i.name}`}
                          onClick={() => run(() => m.unfreeze.mutateAsync(i.id), 'Value is live again')}>
                          <Sun className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      ) : (
                        <button type="button" className="btn-icon" aria-label={`Freeze ${i.name}`}
                          onClick={() => run(() => m.freeze.mutateAsync(i.id), 'Value frozen')}>
                          <Snowflake className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      )
                    )}
                    <button type="button" className="btn-icon" aria-label={`Edit ${i.name}`} onClick={() => setDialog({ kind: 'edit', item: i })}>
                      <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button type="button" className="btn-icon" aria-label={`Delete ${i.name}`} onClick={() => setDialog({ kind: 'delete', item: i })}>
                      <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row" colSpan={3} className="text-left px-4 py-2 text-xs text-ink-muted">Included totals</th>
                <td colSpan={5} className="px-4 py-2 text-xs text-ink-secondary">
                  Assets {fmtMoney(totals.assets)} - Liabilities {fmtMoney(totals.liabilities)} - Net{' '}
                  <strong className="text-ink-primary">{fmtMoney(totals.net)}</strong>
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      <TypeRulesPanel planId={planId} rules={rulesQ.data} loading={rulesQ.isLoading} error={rulesQ.error} />

      {dialog?.kind === 'create' && (
        <ItemFormModal
          title="Add item" initial={DEFAULT_ITEM_FORM} typeOptions={rulesQ.data ?? []}
          busy={m.create.isPending} error={m.create.error} onClose={close}
          onSubmit={async p => { await m.create.mutateAsync(p); toast.success('Item added'); close() }}
        />
      )}
      {dialog?.kind === 'edit' && (
        <ItemFormModal
          title="Edit item" initial={itemToForm(dialog.item)} typeOptions={rulesQ.data ?? []} lockKind
          busy={m.update.isPending} error={m.update.error} onClose={close}
          onSubmit={async p => { await m.update.mutateAsync({ id: dialog.item.id, input: p }); toast.success('Item updated'); close() }}
        />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog
          title="Delete item"
          message={<>Remove <strong>{dialog.item.name}</strong> from this plan? Tracking data is not affected.</>}
          busy={m.remove.isPending} error={m.remove.error} onClose={close}
          onConfirm={async () => {
            try { await m.remove.mutateAsync(dialog.item.id); toast.success('Item deleted'); close() } catch { /* shown via error */ }
          }}
        />
      )}
      {dialog?.kind === 'import' && <ImportTrackingSetDialog planId={planId} onClose={close} />}
    </div>
  )
}

// ── Item form ─────────────────────────────────────────────────────────────────

export function ItemFormModal({
  title, initial, typeOptions, lockKind, busy, error, onClose, onSubmit,
}: {
  title: string
  initial: ItemFormState
  typeOptions: TypeRule[]
  lockKind?: boolean
  busy: boolean
  error: unknown
  onClose: () => void
  onSubmit: (payload: NonNullable<ReturnType<typeof validateItemForm>['payload']>) => Promise<void>
}) {
  const [form, setForm] = useState<ItemFormState>(initial)
  const [errors, setErrors] = useState<FormErrors>({})
  const set = <K extends keyof ItemFormState>(k: K, v: ItemFormState[K]) => setForm(f => ({ ...f, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const { errors: errs, payload } = validateItemForm(form)
    setErrors(errs)
    if (!payload) return
    try { await onSubmit(payload) } catch { /* surfaced via `error` */ }
  }

  return (
    <Modal title={title} onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div className="grid sm:grid-cols-2 gap-3">
          <SelectField
            label="Kind" value={form.kind} onChange={v => set('kind', v)}
            options={[{ value: 'asset', label: 'Asset' }, { value: 'liability', label: 'Liability' }]}
            disabled={lockKind}
            hint={lockKind ? 'Kind cannot be changed after creation' : undefined}
          />
          <TextField label="Name" value={form.name} onChange={v => set('name', v)} error={errors.name} maxLength={255} required />
          <NumberField label="Amount (THB)" value={form.amount} onChange={v => set('amount', v)} error={errors.amount} />
          <SelectField
            label="Item type" value={form.itemTypeId} onChange={v => set('itemTypeId', v)}
            options={[{ value: '', label: 'None' }, ...typeOptions.map(t => ({ value: t.itemTypeId, label: t.label }))]}
          />
          {form.kind === 'asset' ? (
            <NumberField label="Return (% per year)" value={form.returnRatePct} onChange={v => set('returnRatePct', v)} error={errors.returnRatePct}
              hint="Blank uses the plan default" />
          ) : (
            <>
              <NumberField label="Interest rate (% per year)" value={form.interestRatePct} onChange={v => set('interestRatePct', v)} error={errors.interestRatePct} />
              <NumberField label="Monthly payment (THB)" value={form.monthlyPayment} onChange={v => set('monthlyPayment', v)} error={errors.monthlyPayment} />
              <NumberField label="Remaining term (months)" value={form.remainingTermMonths} onChange={v => set('remainingTermMonths', v)} error={errors.remainingTermMonths} />
            </>
          )}
          <NumberField label="Withdrawal priority" value={form.withdrawalPriority} onChange={v => set('withdrawalPriority', v)} error={errors.withdrawalPriority}
            hint="Lower numbers are drawn first" />
          <SelectField<IncludeChoice>
            label="Include in projections" value={form.include} onChange={v => set('include', v)}
            options={[
              { value: 'default', label: 'Follow type rule' },
              { value: 'include', label: 'Always include' },
              { value: 'exclude', label: 'Always exclude' },
            ]}
          />
        </div>
        <CheckboxField label="Liquid (can be sold to fund retirement)" checked={form.isLiquid} onChange={v => set('isLiquid', v)} />
        <FpErrorBanner error={error} />
        <FormActions busy={busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}

// ── Import dialog ─────────────────────────────────────────────────────────────

export function ImportTrackingSetDialog({ planId, onClose }: { planId: string; onClose: () => void }) {
  const setsQ = useQuery({ queryKey: ['tracking-sets'], queryFn: trackingService.listSets, staleTime: 30_000 })
  const { importSet } = useFpItemMutations(planId)
  const [setId, setSetId] = useState('')
  const [mode, setMode] = useState<'live' | 'frozen'>('live')
  const [skipExisting, setSkipExisting] = useState(true)
  const [result, setResult] = useState<{ created: number; skipped: number } | null>(null)

  useEffect(() => {
    if (!setId && setsQ.data && setsQ.data.length > 0) setSetId(setsQ.data[0].id)
  }, [setsQ.data, setId])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!setId) return
    try {
      const r = await importSet.mutateAsync({ trackingSetId: setId, mode, skipExisting })
      setResult({ created: r.created, skipped: r.skipped })
    } catch { /* surfaced via importSet.error */ }
  }

  return (
    <Modal title="Import from tracking set" onClose={onClose}>
      {result ? (
        <div className="space-y-3">
          <p role="status" className="text-sm text-ink-primary">
            Imported {result.created} item(s); skipped {result.skipped} already in the plan.
          </p>
          <div className="flex justify-end"><button type="button" className="btn-primary text-sm px-4 py-1.5" onClick={onClose}>Done</button></div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3" noValidate>
          {setsQ.isLoading ? (
            <LoadingBlock label="Loading tracking sets..." />
          ) : setsQ.isError ? (
            <FpErrorBanner error={setsQ.error} onRetry={() => setsQ.refetch()} />
          ) : (setsQ.data ?? []).length === 0 ? (
            <p className="text-xs text-ink-muted">No tracking sets yet. Create one from the Tracking module first.</p>
          ) : (
            <SelectField label="Tracking set" value={setId} onChange={setSetId}
              options={(setsQ.data ?? []).map(s => ({ value: s.id, label: s.name }))} />
          )}
          <fieldset className="space-y-2">
            <legend className="text-xs font-medium text-ink-secondary mb-1">Value mode</legend>
            <label className="flex items-start gap-2 text-xs text-ink-secondary">
              <input type="radio" name="fp-import-mode" checked={mode === 'live'} onChange={() => setMode('live')} />
              <span><strong className="text-ink-primary">Live</strong> - follows the latest tracked balance and updates when you refresh.</span>
            </label>
            <label className="flex items-start gap-2 text-xs text-ink-secondary">
              <input type="radio" name="fp-import-mode" checked={mode === 'frozen'} onChange={() => setMode('frozen')} />
              <span><strong className="text-ink-primary">Frozen</strong> - snapshots today&apos;s latest balance; stays fixed until you unfreeze it.</span>
            </label>
          </fieldset>
          <CheckboxField label="Skip items already in this plan" checked={skipExisting} onChange={setSkipExisting} />
          <FpErrorBanner error={importSet.error} />
          <FormActions busy={importSet.isPending} submitLabel="Import" onCancel={onClose} />
        </form>
      )}
    </Modal>
  )
}

// ── Type rules ────────────────────────────────────────────────────────────────

/** Include/exclude whole item types (e.g. leave property out of retirement assets). */
export function TypeRulesPanel({
  planId, rules, loading, error,
}: { planId: string; rules: TypeRule[] | undefined; loading: boolean; error: unknown }) {
  const save = useFpTypeRulesMutation(planId)
  const [draft, setDraft] = useState<Record<string, boolean>>({})

  useEffect(() => {
    if (rules) setDraft(Object.fromEntries(rules.map(r => [r.itemTypeId, r.included])))
  }, [rules])

  const dirty = !!rules && rules.some(r => draft[r.itemTypeId] !== r.included)

  return (
    <section className="card p-4 space-y-3" aria-labelledby="fp-type-rules">
      <div>
        <h2 id="fp-type-rules" className="text-sm font-semibold text-ink-primary">Item type rules</h2>
        <p className="text-xs text-ink-muted">Untick a type to exclude all of its items from projections. Per-item overrides win.</p>
      </div>
      {loading ? (
        <LoadingBlock label="Loading rules..." />
      ) : error ? (
        <FpErrorBanner error={error} />
      ) : !rules || rules.length === 0 ? (
        <p className="text-xs text-ink-muted">No item types available.</p>
      ) : (
        <ul className="grid sm:grid-cols-2 gap-2">
          {rules.map(r => (
            <li key={r.itemTypeId}>
              <CheckboxField
                label={`${r.label}${r.countsAsProperty ? ' (property)' : ''}`}
                checked={draft[r.itemTypeId] ?? r.included}
                onChange={v => setDraft(d => ({ ...d, [r.itemTypeId]: v }))}
              />
            </li>
          ))}
        </ul>
      )}
      <FpErrorBanner error={save.error} />
      <button
        type="button"
        className="btn-primary text-xs px-3 py-1.5"
        disabled={!dirty || save.isPending}
        onClick={async () => {
          try {
            await save.mutateAsync(Object.entries(draft).map(([itemTypeId, included]) => ({ itemTypeId, included })))
            toast.success('Type rules saved')
          } catch { /* shown via save.error */ }
        }}
      >
        Save rules
      </button>
    </section>
  )
}
