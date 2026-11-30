'use client'

import { useState, type FormEvent } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { format } from 'date-fns'
import toast from 'react-hot-toast'
import { Copy, ListChecks, Pencil, Plus, Trash2 } from 'lucide-react'
import { useFpPlanMutations, useFpPlans, useFpProfile } from '@/hooks/useFinancialPlan'
import type { PlanSummary } from '@/services/financialPlan'
import { DEFAULT_PLAN_FORM, validatePlanForm, type FormErrors, type PlanFormState } from '@/lib/financial-plan-forms'
import {
  CheckboxField, ConfirmDialog, EmptyBlock, FormActions, FpErrorBanner, LoadingBlock, Modal, NumberField, TextField,
} from './common'

const fmtDate = (iso: string) => {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : format(d, 'dd MMM yyyy')
}

type Dialog =
  | { kind: 'create' }
  | { kind: 'rename'; plan: PlanSummary }
  | { kind: 'copy'; plan: PlanSummary }
  | { kind: 'delete'; plan: PlanSummary }
  | null

/** Plans list: create / open / rename / copy / delete (type-name confirm). */
export function PlansList() {
  const router = useRouter()
  const plansQ = useFpPlans()
  const profileQ = useFpProfile()
  const m = useFpPlanMutations()
  const [dialog, setDialog] = useState<Dialog>(null)
  const close = () => {
    setDialog(null)
    m.create.reset(); m.rename.reset(); m.copy.reset(); m.remove.reset()
  }

  const plans = plansQ.data?.items ?? []
  const missingDob = profileQ.isSuccess && !profileQ.data?.dateOfBirth

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-xl font-bold text-ink-primary flex items-center gap-2">
            <ListChecks className="w-5 h-5 text-brand-400" aria-hidden="true" />
            Financial Plans
          </h1>
          <p className="text-xs text-ink-muted mt-0.5">
            Model retirement readiness from your assets, liabilities, income and future expenses.
          </p>
        </div>
        <button type="button" onClick={() => setDialog({ kind: 'create' })} className="btn-primary text-xs px-3 py-1.5">
          <Plus className="w-3.5 h-3.5" aria-hidden="true" /> New plan
        </button>
      </div>

      {missingDob && (
        <div role="status" className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
          Add your date of birth in{' '}
          <Link href="/financial-plan/profile" className="underline font-medium">Personal Facts</Link>{' '}
          before running projections.
        </div>
      )}

      {plansQ.isLoading ? (
        <LoadingBlock label="Loading plans..." />
      ) : plansQ.isError ? (
        <FpErrorBanner error={plansQ.error} onRetry={() => plansQ.refetch()} />
      ) : plans.length === 0 ? (
        <EmptyBlock>
          <p>No plans yet.</p>
          <button type="button" onClick={() => setDialog({ kind: 'create' })} className="btn-primary text-xs px-3 py-1.5 mt-3">
            Create your first plan
          </button>
        </EmptyBlock>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {plans.map(p => (
            <li key={p.id} className="card p-4 space-y-3">
              <div>
                <Link href={`/financial-plan/plans/${p.id}`} className="text-sm font-semibold text-ink-primary hover:text-brand-400">
                  {p.name}
                </Link>
                {p.description && <p className="text-xs text-ink-muted mt-0.5 line-clamp-2">{p.description}</p>}
              </div>
              <p className="text-xs text-ink-secondary">
                Retire at {p.retirementAge} - plan to {p.lifespanAge}
                <span className="text-ink-muted"> - updated {fmtDate(p.updatedAt)}</span>
              </p>
              <div className="flex items-center gap-1">
                <Link href={`/financial-plan/plans/${p.id}`} className="btn-ghost text-xs px-2 py-1">Open</Link>
                <button type="button" className="btn-icon" aria-label={`Rename ${p.name}`} onClick={() => setDialog({ kind: 'rename', plan: p })}>
                  <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
                <button type="button" className="btn-icon" aria-label={`Copy ${p.name}`} onClick={() => setDialog({ kind: 'copy', plan: p })}>
                  <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
                <button type="button" className="btn-icon" aria-label={`Delete ${p.name}`} onClick={() => setDialog({ kind: 'delete', plan: p })}>
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {dialog?.kind === 'create' && (
        <CreatePlanModal
          busy={m.create.isPending}
          error={m.create.error}
          onClose={close}
          onSubmit={async payload => {
            const created = await m.create.mutateAsync(payload)
            toast.success('Plan created')
            close()
            router.push(`/financial-plan/plans/${created.id}`)
          }}
        />
      )}
      {dialog?.kind === 'rename' && (
        <NameModal
          title="Rename plan"
          initial={dialog.plan.name}
          submitLabel="Rename"
          busy={m.rename.isPending}
          error={m.rename.error}
          onClose={close}
          onSubmit={async name => {
            await m.rename.mutateAsync({ id: dialog.plan.id, name })
            toast.success('Plan renamed')
            close()
          }}
        />
      )}
      {dialog?.kind === 'copy' && (
        <NameModal
          title="Copy plan"
          initial={`${dialog.plan.name} (copy)`}
          submitLabel="Copy"
          withScenarios
          busy={m.copy.isPending}
          error={m.copy.error}
          onClose={close}
          onSubmit={async (name, includeScenarios) => {
            const copy = await m.copy.mutateAsync({ id: dialog.plan.id, name, includeScenarios })
            toast.success('Plan copied')
            close()
            router.push(`/financial-plan/plans/${copy.id}`)
          }}
        />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog
          title="Delete plan"
          message={
            <>
              This permanently deletes <strong>{dialog.plan.name}</strong> with its assets, income, expenses and scenarios.
            </>
          }
          requireText={dialog.plan.name}
          busy={m.remove.isPending}
          error={m.remove.error}
          onClose={close}
          onConfirm={async () => {
            try {
              await m.remove.mutateAsync(dialog.plan.id)
              toast.success('Plan deleted')
              close()
            } catch {
              /* surfaced via m.remove.error */
            }
          }}
        />
      )}
    </div>
  )
}

function CreatePlanModal({
  busy, error, onClose, onSubmit,
}: {
  busy: boolean
  error: unknown
  onClose: () => void
  onSubmit: (payload: NonNullable<ReturnType<typeof validatePlanForm>['payload']>) => Promise<void>
}) {
  const [form, setForm] = useState<PlanFormState>(DEFAULT_PLAN_FORM)
  const [errors, setErrors] = useState<FormErrors>({})
  const set = <K extends keyof PlanFormState>(k: K, v: PlanFormState[K]) => setForm(f => ({ ...f, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const { errors: errs, payload } = validatePlanForm(form)
    setErrors(errs)
    if (!payload) return
    try { await onSubmit(payload) } catch { /* surfaced via `error` */ }
  }

  return (
    <Modal title="New plan" onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-3">
        <TextField label="Plan name" value={form.name} onChange={v => set('name', v)} error={errors.name} maxLength={255} required />
        <div className="grid grid-cols-2 gap-3">
          <NumberField label="Retirement age" value={form.retirementAge} onChange={v => set('retirementAge', v)} error={errors.retirementAge} />
          <NumberField label="Lifespan age" value={form.lifespanAge} onChange={v => set('lifespanAge', v)} error={errors.lifespanAge} />
        </div>
        <p className="text-[11px] text-ink-muted">
          Other assumptions (inflation, returns, expenses) start with sensible defaults and can be edited in the plan.
        </p>
        <FpErrorBanner error={error} />
        <FormActions busy={busy} submitLabel="Create plan" onCancel={onClose} />
      </form>
    </Modal>
  )
}

function NameModal({
  title, initial, submitLabel, withScenarios, busy, error, onClose, onSubmit,
}: {
  title: string
  initial: string
  submitLabel: string
  withScenarios?: boolean
  busy: boolean
  error: unknown
  onClose: () => void
  onSubmit: (name: string, includeScenarios: boolean) => Promise<void>
}) {
  const [name, setName] = useState(initial)
  const [includeScenarios, setIncludeScenarios] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const t = name.trim()
    if (!t) return setErr('Name is required')
    if (t.length > 255) return setErr('Name must be at most 255 characters')
    setErr(null)
    try { await onSubmit(t, includeScenarios) } catch { /* surfaced via `error` */ }
  }

  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-3">
        <TextField label="Plan name" value={name} onChange={setName} error={err} maxLength={255} required />
        {withScenarios && <CheckboxField label="Include scenarios" checked={includeScenarios} onChange={setIncludeScenarios} />}
        <FpErrorBanner error={error} />
        <FormActions busy={busy} submitLabel={submitLabel} onCancel={onClose} />
      </form>
    </Modal>
  )
}
