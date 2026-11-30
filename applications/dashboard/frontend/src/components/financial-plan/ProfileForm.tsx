'use client'

import { useEffect, useState, type FormEvent } from 'react'
import toast from 'react-hot-toast'
import { UserRound } from 'lucide-react'
import { useFpProfile, useFpProfileMutation } from '@/hooks/useFinancialPlan'
import { validateDob } from '@/lib/financial-plan-forms'
import { FormActions, FpErrorBanner, LoadingBlock, TextField } from './common'

/**
 * Personal Facts: the date of birth that anchors every projection. The value
 * lives only in server state (never localStorage / logs).
 */
export function ProfileForm() {
  const profileQ = useFpProfile()
  const save = useFpProfileMutation()
  const [dob, setDob] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (profileQ.data) setDob(profileQ.data.dateOfBirth ?? '')
  }, [profileQ.data])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const err = validateDob(dob)
    setError(err)
    if (err) return
    try {
      await save.mutateAsync(dob || null)
      toast.success('Personal facts saved')
    } catch {
      /* surfaced via save.error */
    }
  }

  return (
    <div className="space-y-4 max-w-xl">
      <div>
        <h1 className="text-xl font-bold text-ink-primary flex items-center gap-2">
          <UserRound className="w-5 h-5 text-brand-400" aria-hidden="true" />
          Personal Facts
        </h1>
        <p className="text-xs text-ink-muted mt-0.5">
          Your date of birth is used to work out your current age for retirement projections. It is private to you.
        </p>
      </div>

      {profileQ.isLoading ? (
        <LoadingBlock />
      ) : profileQ.isError ? (
        <FpErrorBanner error={profileQ.error} onRetry={() => profileQ.refetch()} />
      ) : (
        <form onSubmit={submit} noValidate className="card p-4 space-y-4">
          <TextField label="Date of birth" type="date" value={dob} onChange={setDob} error={error} />
          <p className="text-xs text-ink-secondary" aria-live="polite">
            {profileQ.data?.currentAge != null ? `Current age: ${profileQ.data.currentAge}` : 'Current age: not set'}
          </p>
          <FpErrorBanner error={save.error} />
          <FormActions busy={save.isPending} />
        </form>
      )}
    </div>
  )
}
