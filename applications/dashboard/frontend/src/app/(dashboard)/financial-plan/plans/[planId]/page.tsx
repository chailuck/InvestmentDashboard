'use client'

import { Suspense } from 'react'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { PlanWorkspace } from '@/components/financial-plan/PlanWorkspace'
import { EmptyBlock, LoadingBlock } from '@/components/financial-plan/common'

/** Plan ids are server-generated UUIDs; anything else never reaches the API. */
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export default function FinancialPlanDetailPage() {
  const params = useParams<{ planId: string }>()
  const planId = Array.isArray(params?.planId) ? params.planId[0] : params?.planId
  if (!planId) return null
  if (!UUID_RE.test(planId)) {
    return (
      <EmptyBlock>
        <p>Plan not found.</p>
        <Link href="/financial-plan/plans" className="text-xs text-brand-400 underline">
          Back to plans
        </Link>
      </EmptyBlock>
    )
  }
  return (
    <Suspense fallback={<LoadingBlock label="Loading plan..." />}>
      <PlanWorkspace planId={planId} />
    </Suspense>
  )
}
