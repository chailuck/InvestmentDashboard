'use client'

import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import Link from 'next/link'
import { AlertCircle, Info, Loader2, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { parseFpError } from '@/services/financialPlan'

// ── Disclaimer ────────────────────────────────────────────────────────────────

export const DISCLAIMER_TEXT =
  'Illustrative projections only, not financial advice. Based on your assumptions; returns are not guaranteed; no tax modelling.'

/** Non-dismissable "not financial advice" text shown on every result view. */
export function DisclaimerBanner({ className }: { className?: string }) {
  return (
    <p
      role="note"
      data-testid="fp-disclaimer"
      className={cn(
        'flex items-start gap-2 text-[11px] text-ink-muted bg-surface-elevated/60 border border-border/40 rounded-lg px-3 py-2',
        className,
      )}
    >
      <Info className="w-3.5 h-3.5 shrink-0 mt-px" aria-hidden="true" />
      <span>{DISCLAIMER_TEXT}</span>
    </p>
  )
}

// ── Error banner ──────────────────────────────────────────────────────────────

/**
 * Renders any thrown API error. Maps DOB_REQUIRED / DOB_IN_FUTURE to a link to
 * Personal Facts, 409 to a reload prompt and 429 to the retry-after message.
 */
export function FpErrorBanner({
  error,
  onRetry,
  onReload,
  className,
}: {
  error: unknown
  onRetry?: () => void
  onReload?: () => void
  className?: string
}) {
  if (!error) return null
  const e = parseFpError(error)
  const needsDob = e.code === 'DOB_REQUIRED' || e.code === 'DOB_IN_FUTURE' || e.code === 'DOB_INVALID'
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-wrap items-center gap-2 text-xs rounded-lg px-3 py-2 border',
        needsDob ? 'text-amber-300 bg-amber-500/10 border-amber-500/30' : 'text-loss bg-loss/10 border-loss/20',
        className,
      )}
    >
      <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      {needsDob ? (
        <span>
          {e.code === 'DOB_REQUIRED'
            ? 'Your date of birth is needed to run projections.'
            : e.code === 'DOB_INVALID'
              ? 'Your date of birth is not valid - please correct it.'
              : 'Your date of birth is in the future - please correct it.'}{' '}
          <Link href="/financial-plan/profile" className="underline font-medium">
            Open Personal Facts
          </Link>
        </span>
      ) : e.status === 409 ? (
        <span>This item changed elsewhere ({e.message}). Please reload and try again.</span>
      ) : (
        <span>{e.message}</span>
      )}
      {e.status === 409 && onReload && (
        <button type="button" onClick={onReload} className="underline font-medium">
          Reload
        </button>
      )}
      {e.status !== 409 && !needsDob && onRetry && (
        <button type="button" onClick={onRetry} className="underline font-medium">
          Retry
        </button>
      )}
    </div>
  )
}

export function LoadingBlock({ label = 'Loading...' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center py-10 gap-2 text-ink-muted text-sm">
      <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> {label}
    </div>
  )
}

export function EmptyBlock({ children }: { children: ReactNode }) {
  return <div className="py-8 text-center text-ink-muted text-sm card">{children}</div>
}

// ── Modal ─────────────────────────────────────────────────────────────────────

export function Modal({
  title,
  onClose,
  children,
  wide,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  const titleId = useId()
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    // Move focus into the dialog (first focusable control).
    const first = ref.current?.querySelector<HTMLElement>('input, select, textarea, button:not([data-modal-close])')
    first?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={e => e.stopPropagation()}
        className={cn(
          'bg-surface-card border border-border/60 rounded-2xl shadow-2xl w-full max-h-[90vh] overflow-y-auto',
          wide ? 'max-w-2xl' : 'max-w-md',
        )}
      >
        <div className="flex items-center justify-between px-5 pt-4">
          <h2 id={titleId} className="text-sm font-semibold text-ink-primary">
            {title}
          </h2>
          <button type="button" data-modal-close onClick={onClose} aria-label="Close dialog" className="btn-icon">
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
        <div className="p-5 space-y-4">{children}</div>
      </div>
    </div>
  )
}

/** Delete confirmation. With `requireText`, the user must type that text exactly. */
export function ConfirmDialog({
  title,
  message,
  confirmLabel = 'Delete',
  requireText,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  title: string
  message: ReactNode
  confirmLabel?: string
  requireText?: string
  busy?: boolean
  error?: unknown
  onConfirm: () => void
  onClose: () => void
}) {
  const [typed, setTyped] = useState('')
  const inputId = useId()
  const allowed = !requireText || typed === requireText
  return (
    <Modal title={title} onClose={onClose}>
      <div className="text-xs text-ink-secondary">{message}</div>
      {requireText && (
        <div>
          <label htmlFor={inputId} className="block text-xs text-ink-secondary mb-1">
            Type <span className="font-mono text-ink-primary">{requireText}</span> to confirm
          </label>
          <input id={inputId} className="input" value={typed} onChange={e => setTyped(e.target.value)} autoComplete="off" />
        </div>
      )}
      <FpErrorBanner error={error} />
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onClose} className="btn-ghost text-sm px-4 py-1.5">
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={busy || !allowed}
          className="text-sm px-4 py-1.5 rounded-lg bg-loss/15 text-loss border border-loss/30 hover:bg-loss/25 transition-colors flex items-center gap-2 disabled:opacity-50"
        >
          {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />}
          {confirmLabel}
        </button>
      </div>
    </Modal>
  )
}

// ── Form controls ─────────────────────────────────────────────────────────────

interface FieldShellProps {
  label: string
  error?: string | null
  hint?: string
  className?: string
}

function FieldShell({
  label,
  error,
  hint,
  id,
  className,
  children,
}: FieldShellProps & { id: string; children: ReactNode }) {
  return (
    <div className={className}>
      <label htmlFor={id} className="block text-xs font-medium text-ink-secondary mb-1">
        {label}
      </label>
      {children}
      {hint && !error && (
        <p id={`${id}-hint`} className="text-[10px] text-ink-muted mt-0.5">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-err`} role="alert" className="text-[11px] text-loss mt-0.5">
          {error}
        </p>
      )}
    </div>
  )
}

export function TextField({
  label,
  value,
  onChange,
  error,
  hint,
  className,
  type = 'text',
  placeholder,
  maxLength,
  inputMode,
  required,
}: FieldShellProps & {
  value: string
  onChange: (v: string) => void
  type?: 'text' | 'date' | 'number'
  placeholder?: string
  maxLength?: number
  inputMode?: 'decimal' | 'numeric' | 'text'
  required?: boolean
}) {
  const id = useId()
  return (
    <FieldShell label={label} error={error} hint={hint} id={id} className={className}>
      <input
        id={id}
        type={type}
        className={cn('input', error && 'border-loss')}
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
        maxLength={maxLength}
        inputMode={inputMode}
        required={required}
        aria-required={required || undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-err` : hint ? `${id}-hint` : undefined}
      />
    </FieldShell>
  )
}

/** Numeric text input (state kept as a string so partially-typed values survive). */
export function NumberField(props: Omit<Parameters<typeof TextField>[0], 'type' | 'inputMode'>) {
  return <TextField {...props} inputMode="decimal" />
}

export function SelectField<T extends string>({
  label,
  value,
  onChange,
  options,
  error,
  hint,
  className,
  disabled,
}: FieldShellProps & {
  value: T
  onChange: (v: T) => void
  options: { value: T; label: string }[]
  disabled?: boolean
}) {
  const id = useId()
  return (
    <FieldShell label={label} error={error} hint={hint} id={id} className={className}>
      <select
        id={id}
        className="input"
        value={value}
        onChange={e => onChange(e.target.value as T)}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-err` : undefined}
      >
        {options.map(o => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </FieldShell>
  )
}

export function CheckboxField({
  label,
  checked,
  onChange,
  className,
}: {
  label: string
  checked: boolean
  onChange: (v: boolean) => void
  className?: string
}) {
  const id = useId()
  return (
    <div className={cn('flex items-center gap-2', className)}>
      <input id={id} type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />
      <label htmlFor={id} className="text-xs text-ink-secondary">
        {label}
      </label>
    </div>
  )
}

export function FormActions({
  busy,
  submitLabel = 'Save',
  onCancel,
}: {
  busy?: boolean
  submitLabel?: string
  onCancel?: () => void
}) {
  return (
    <div className="flex gap-2 justify-end">
      {onCancel && (
        <button type="button" onClick={onCancel} className="btn-ghost text-sm px-4 py-1.5">
          Cancel
        </button>
      )}
      <button type="submit" disabled={busy} className="btn-primary text-sm px-4 py-1.5">
        {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />}
        {submitLabel}
      </button>
    </div>
  )
}
