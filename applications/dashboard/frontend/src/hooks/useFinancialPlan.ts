'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  financialPlanService as svc,
  planDetailToUpdate,
  type CompareRequest,
  type ExpenseInput,
  type ImportTrackingSetInput,
  type IncomeStreamInput,
  type PlanExpenseInput,
  type PlanInput,
  type PlanItemInput,
  type PlanUpdateInput,
  type ProjectionRequest,
  type ScenarioInput,
  type SolveRequest,
} from '@/services/financialPlan'

/**
 * TanStack Query hooks for the Personal Financial Plan module. Server state
 * only; nothing is persisted client-side. Mutations invalidate ONLY the owning
 * plan's keys (prefix ['fp','plan',planId]) plus the plan list where relevant -
 * never another plan's cache.
 */

export const fpKeys = {
  profile: ['fp', 'profile'] as const,
  templates: ['fp', 'templates'] as const,
  plans: ['fp', 'plans'] as const,
  plan: (id: string) => ['fp', 'plan', id] as const,
  items: (id: string) => ['fp', 'plan', id, 'items'] as const,
  typeRules: (id: string) => ['fp', 'plan', id, 'type-rules'] as const,
  streams: (id: string) => ['fp', 'plan', id, 'streams'] as const,
  expenses: (id: string) => ['fp', 'plan', id, 'expenses'] as const,
  scenarios: (id: string) => ['fp', 'plan', id, 'scenarios'] as const,
  projection: (id: string, body: ProjectionRequest, detail?: string) =>
    ['fp', 'plan', id, 'projection', body, detail ?? null] as const,
  compare: (id: string, body: CompareRequest) => ['fp', 'plan', id, 'compare', body] as const,
}

/** Never retry 4xx - they are deterministic (DOB_REQUIRED, 404, 422...). */
const retryOnlyServerErrors = (count: number, err: unknown): boolean => {
  const status = (err as { response?: { status?: number } })?.response?.status
  if (status !== undefined && status >= 400 && status < 500) return false
  return count < 1
}

// ── Queries ──────────────────────────────────────────────────────────────────

export const useFpProfile = () =>
  useQuery({ queryKey: fpKeys.profile, queryFn: svc.getProfile, retry: retryOnlyServerErrors })

export const useFpPlans = () =>
  useQuery({ queryKey: fpKeys.plans, queryFn: () => svc.listPlans({ limit: 50 }), retry: retryOnlyServerErrors })

export const useFpPlan = (planId: string) =>
  useQuery({ queryKey: fpKeys.plan(planId), queryFn: () => svc.getPlan(planId), retry: retryOnlyServerErrors })

export const useFpItems = (planId: string) =>
  useQuery({ queryKey: fpKeys.items(planId), queryFn: () => svc.listItems(planId), retry: retryOnlyServerErrors })

export const useFpTypeRules = (planId: string) =>
  useQuery({ queryKey: fpKeys.typeRules(planId), queryFn: () => svc.getTypeRules(planId), retry: retryOnlyServerErrors })

export const useFpStreams = (planId: string) =>
  useQuery({ queryKey: fpKeys.streams(planId), queryFn: () => svc.listStreams(planId), retry: retryOnlyServerErrors })

export const useFpExpenses = (planId: string) =>
  useQuery({ queryKey: fpKeys.expenses(planId), queryFn: () => svc.listExpenses(planId), retry: retryOnlyServerErrors })

export const useFpScenarios = (planId: string) =>
  useQuery({ queryKey: fpKeys.scenarios(planId), queryFn: () => svc.listScenarios(planId), retry: retryOnlyServerErrors })

export const useFpTemplates = () =>
  useQuery({ queryKey: fpKeys.templates, queryFn: () => svc.listTemplates(), retry: retryOnlyServerErrors })

export const useFpProjection = (
  planId: string,
  body: ProjectionRequest,
  opts: { enabled?: boolean; detail?: 'items' } = {},
) =>
  useQuery({
    queryKey: fpKeys.projection(planId, body, opts.detail),
    queryFn: () => svc.project(planId, body, opts.detail),
    enabled: opts.enabled ?? true,
    retry: retryOnlyServerErrors,
    staleTime: 30_000,
  })

export const useFpCompare = (planId: string, body: CompareRequest, enabled: boolean) =>
  useQuery({
    queryKey: fpKeys.compare(planId, body),
    queryFn: () => svc.compare(planId, body),
    enabled,
    retry: false,
    staleTime: 30_000,
  })

// ── Mutations ────────────────────────────────────────────────────────────────

/** Invalidate everything owned by one plan (never another plan). */
function usePlanInvalidator(planId: string) {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: fpKeys.plan(planId) })
}

export function useFpProfileMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (dob: string | null) => svc.putProfile(dob),
    onSuccess: () => {
      // A DOB change affects every plan's projection.
      qc.invalidateQueries({ queryKey: fpKeys.profile })
      qc.invalidateQueries({ queryKey: ['fp', 'plan'] })
    },
  })
}

export function useFpPlanMutations() {
  const qc = useQueryClient()
  const refreshList = () => qc.invalidateQueries({ queryKey: fpKeys.plans })
  return {
    create: useMutation({ mutationFn: (i: PlanInput) => svc.createPlan(i), onSuccess: refreshList }),
    copy: useMutation({
      mutationFn: (v: { id: string; name?: string | null; includeScenarios: boolean }) =>
        svc.copyPlan(v.id, { name: v.name, includeScenarios: v.includeScenarios }),
      onSuccess: refreshList,
    }),
    rename: useMutation({
      mutationFn: async (v: { id: string; name: string }) => {
        const detail = await svc.getPlan(v.id)
        return svc.updatePlan(v.id, planDetailToUpdate(detail, { name: v.name }))
      },
      onSuccess: (_d, v) => {
        refreshList()
        qc.invalidateQueries({ queryKey: fpKeys.plan(v.id) })
      },
    }),
    remove: useMutation({
      mutationFn: (id: string) => svc.deletePlan(id),
      onSuccess: (_d, id) => {
        qc.removeQueries({ queryKey: fpKeys.plan(id) })
        refreshList()
      },
    }),
  }
}

export function useFpUpdatePlan(planId: string) {
  const qc = useQueryClient()
  const invalidate = usePlanInvalidator(planId)
  return useMutation({
    mutationFn: (input: PlanUpdateInput) => svc.updatePlan(planId, input),
    onSuccess: () => {
      invalidate()
      qc.invalidateQueries({ queryKey: fpKeys.plans })
    },
  })
}

export function useFpTypeRulesMutation(planId: string) {
  const invalidate = usePlanInvalidator(planId)
  return useMutation({
    mutationFn: (rules: { itemTypeId: string; included: boolean }[]) => svc.putTypeRules(planId, rules),
    onSuccess: invalidate,
  })
}

export function useFpItemMutations(planId: string) {
  const invalidate = usePlanInvalidator(planId)
  const opts = { onSuccess: invalidate }
  return {
    create: useMutation({ mutationFn: (i: PlanItemInput) => svc.createItem(planId, i), ...opts }),
    update: useMutation({
      mutationFn: (v: { id: string; input: PlanItemInput }) => svc.updateItem(planId, v.id, v.input),
      ...opts,
    }),
    remove: useMutation({ mutationFn: (id: string) => svc.deleteItem(planId, id), ...opts }),
    freeze: useMutation({ mutationFn: (id: string) => svc.freezeItem(planId, id), ...opts }),
    unfreeze: useMutation({ mutationFn: (id: string) => svc.unfreezeItem(planId, id), ...opts }),
    refresh: useMutation({ mutationFn: () => svc.refreshItems(planId), ...opts }),
    importSet: useMutation({
      mutationFn: (i: ImportTrackingSetInput) => svc.importTrackingSet(planId, i),
      ...opts,
    }),
  }
}

export function useFpStreamMutations(planId: string) {
  const invalidate = usePlanInvalidator(planId)
  const opts = { onSuccess: invalidate }
  return {
    create: useMutation({ mutationFn: (i: IncomeStreamInput) => svc.createStream(planId, i), ...opts }),
    update: useMutation({
      mutationFn: (v: { id: string; input: IncomeStreamInput }) => svc.updateStream(planId, v.id, v.input),
      ...opts,
    }),
    remove: useMutation({ mutationFn: (id: string) => svc.deleteStream(planId, id), ...opts }),
  }
}

export function useFpExpenseMutations(planId: string) {
  const invalidate = usePlanInvalidator(planId)
  const opts = { onSuccess: invalidate }
  return {
    create: useMutation({ mutationFn: (i: PlanExpenseInput) => svc.createExpense(planId, i), ...opts }),
    update: useMutation({
      mutationFn: (v: { id: string; input: PlanExpenseInput }) => svc.updateExpense(planId, v.id, v.input),
      ...opts,
    }),
    remove: useMutation({ mutationFn: (id: string) => svc.deleteExpense(planId, id), ...opts }),
    fromTemplate: useMutation({ mutationFn: (tid: string) => svc.addExpenseFromTemplate(planId, tid), ...opts }),
    copyFromPlan: useMutation({
      mutationFn: (v: { sourcePlanId: string; expenseIds?: string[] }) =>
        svc.copyExpensesFromPlan(planId, v.sourcePlanId, v.expenseIds),
      ...opts,
    }),
    resync: useMutation({ mutationFn: (id: string) => svc.resyncExpense(planId, id), ...opts }),
  }
}

export function useFpScenarioMutations(planId: string) {
  const invalidate = usePlanInvalidator(planId)
  const opts = { onSuccess: invalidate }
  return {
    create: useMutation({ mutationFn: (i: ScenarioInput) => svc.createScenario(planId, i), ...opts }),
    update: useMutation({
      mutationFn: (v: { id: string; input: ScenarioInput }) => svc.updateScenario(planId, v.id, v.input),
      ...opts,
    }),
    remove: useMutation({ mutationFn: (id: string) => svc.deleteScenario(planId, id), ...opts }),
  }
}

export function useFpTemplateMutations() {
  const qc = useQueryClient()
  const opts = {
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: fpKeys.templates })
      // out-of-sync flags on plan expenses derive from templates
      qc.invalidateQueries({ queryKey: ['fp', 'plan'] })
    },
  }
  return {
    create: useMutation({ mutationFn: (i: ExpenseInput) => svc.createTemplate(i), ...opts }),
    update: useMutation({
      mutationFn: (v: { id: string; input: ExpenseInput }) => svc.updateTemplate(v.id, v.input),
      ...opts,
    }),
    remove: useMutation({ mutationFn: (id: string) => svc.deleteTemplate(id), ...opts }),
  }
}

/** Solver runs only on explicit user action (never automatic). */
export function useFpSolve(planId: string) {
  const invalidate = usePlanInvalidator(planId)
  return useMutation({
    mutationFn: (body: SolveRequest) => svc.solve(planId, body),
    // A solve with saveAsScenario creates a scenario; refresh only then.
    onSuccess: (_r, body) => {
      if (body.saveAsScenario) invalidate()
    },
  })
}
