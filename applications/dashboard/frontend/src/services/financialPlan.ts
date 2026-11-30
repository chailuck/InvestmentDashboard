import axios from 'axios'
import { apiClient } from './api'

// ── Personal Financial Plan client (ADR-028) ─────────────────────────────────
// Reached through the existing Next.js proxy at
// /api/proxy/api/v1/tracking/financial-plan/... (same path family as the
// Tracking services). Field names are camelCase and mirror the backend schemas
// in tracking-backend/app/schemas/financial_plan/*.
//
// Numeric coercion: money/rates are JSON numbers on responses, but other
// services in this app emit Decimal strings, so every response is passed
// through `coerceNumbers` (whitelisted numeric keys only) defensively.
//
// Privacy: nothing here logs or persists financial values / DOB.

const base = '/tracking/financial-plan'

// ── Shared types ──────────────────────────────────────────────────────────────

export type ExpenseKind = 'one_time' | 'recurring'
export type ExpenseCategory = 'education' | 'housing' | 'health' | 'travel' | 'family' | 'vehicle' | 'other'
export type ExpenseFrequency = 'monthly' | 'quarterly' | 'annual' | 'every_n_years'
export type ExpenseMode = 'ratio' | 'amount'
export type ValueSource = 'manual' | 'live' | 'frozen' | 'cache'
export type SolverLever =
  | 'retirement_age'
  | 'extra_monthly_savings'
  | 'income_increase'
  | 'max_sustainable_income'
  | 'required_return'

export interface Paged<T> { items: T[]; total: number; limit: number; offset: number }

// ── Profile ───────────────────────────────────────────────────────────────────

export interface Profile { dateOfBirth: string | null; currentAge: number | null }

// ── Plans ─────────────────────────────────────────────────────────────────────

export interface PlanInput {
  name: string
  description?: string | null
  retirementAge: number
  lifespanAge: number
  inflationRate: number
  defaultReturnRate: number
  currentLivingExpenseMonthly: number
  retirementExpenseMode: ExpenseMode
  retirementExpenseRatio: number
  retirementExpenseAmountMonthly?: number | null
  targetMonthlyIncome?: number | null
}

export interface PlanUpdateInput extends PlanInput { rowVersion: number }

export interface PlanSummary {
  id: string
  name: string
  description: string | null
  retirementAge: number
  lifespanAge: number
  rowVersion: number
  trackingSetId: string | null
  createdAt: string
  updatedAt: string
}

export interface TypeRuleBrief { itemTypeId: string; label: string; included: boolean }
export interface TypeRule extends TypeRuleBrief { slug: string; countsAsProperty: boolean }

export interface PlanDetail {
  id: string
  name: string
  description: string | null
  retirementAge: number
  lifespanAge: number
  inflationRate: number
  defaultReturnRate: number
  currentLivingExpenseMonthly: number
  retirementExpenseMode: ExpenseMode
  retirementExpenseRatio: number
  retirementExpenseAmountMonthly: number | null
  targetMonthlyIncome: number | null
  rowVersion: number
  trackingSetId: string | null
  effectiveTargetMonthlyIncome: number
  counts: { items: number; streams: number; expenses: number; scenarios: number }
  typeRules: TypeRuleBrief[]
  createdAt: string
  updatedAt: string
}

// ── Items ─────────────────────────────────────────────────────────────────────

export interface PlanItemInput {
  kind: 'asset' | 'liability'
  name: string
  amount: number
  returnRate?: number | null
  interestRate?: number | null
  monthlyPayment?: number | null
  remainingTermMonths?: number | null
  isLiquid: boolean
  withdrawalPriority: number
  itemTypeId?: string | null
  includeOverride?: boolean | null
}

export interface PlanItem {
  id: string
  planId: string
  kind: 'asset' | 'liability'
  name: string
  source: string
  trackingItemId: string | null
  itemTypeId: string | null
  itemType: { id: string; label: string } | null
  amount: number
  isFrozen: boolean
  frozenAsOf: string | null
  returnRate: number | null
  interestRate: number | null
  monthlyPayment: number | null
  remainingTermMonths: number | null
  isLiquid: boolean
  withdrawalPriority: number
  includeOverride: boolean | null
  orderIndex: number
  effectiveAmount: number
  asOf: string | null
  valueSource: ValueSource
  linkBroken: boolean
  included: boolean
  createdAt: string
  updatedAt: string
}

export interface ImportTrackingSetInput {
  trackingSetId: string
  mode: 'live' | 'frozen'
  skipExisting: boolean
}
export interface ImportTrackingSetResult { created: number; skipped: number; items: PlanItem[] }

// ── Income streams ────────────────────────────────────────────────────────────

export interface IncomeStreamInput {
  name: string
  amountMonthly: number
  startAge?: number | null
  endMode: 'retirement' | 'age' | 'lifespan'
  endAge?: number | null
  realGrowthRate: number
}
export interface IncomeStream {
  id: string
  planId: string
  name: string
  amountMonthly: number
  startAge: number | null
  endMode: 'retirement' | 'age' | 'lifespan'
  endAge: number | null
  realGrowthRate: number
  orderIndex: number
  createdAt: string
  updatedAt: string
}

// ── Expenses (templates + plan snapshots) ─────────────────────────────────────

export interface ExpenseInput {
  name: string
  category: ExpenseCategory
  amount: number
  kind: ExpenseKind
  startYear: number
  endYear?: number | null
  frequency?: ExpenseFrequency | null
  intervalYears?: number | null
  realGrowthRate: number
  note?: string | null
}
export interface PlanExpenseInput extends ExpenseInput { enabled: boolean }

export interface ExpenseTemplate {
  id: string
  name: string
  category: ExpenseCategory
  amount: number
  kind: ExpenseKind
  startYear: number
  endYear: number | null
  frequency: ExpenseFrequency | null
  intervalYears: number | null
  realGrowthRate: number
  note: string | null
  createdAt: string
  updatedAt: string
}
export interface PlanExpense extends ExpenseTemplate {
  planId: string
  sourceExpenseId: string | null
  enabled: boolean
  syncedAt: string | null
  outOfSync: boolean
}

// ── Overrides / scenarios ─────────────────────────────────────────────────────

export interface Overrides {
  schemaVersion: 1
  retirementAge?: number
  cashFlow?: {
    extraMonthlySavings?: number
    incomeIncreaseMonthly?: number
    incomeIncreasePercent?: number
    livingExpenseReductionPercent?: number
    debtPaydownLumpSum?: { planItemId: string; amount: number }[]
    extraMonthlyDebtPayment?: { planItemId: string; amount: number }[]
  }
  retirementIncome?: { targetMonthlyIncome?: number; targetReductionPercent?: number }
  investmentReturn?: {
    returnShift?: number
    defaultReturnRate?: number
    itemReturns?: { planItemId: string; returnRate: number }[]
  }
}

export interface ScenarioInput { name: string; description?: string | null; overrides: Overrides }
export interface Scenario {
  id: string
  planId: string
  name: string
  description: string | null
  overrides: Overrides
  hasMissingItemRefs: boolean
  createdAt: string
  updatedAt: string
}

// ── Projection / compare / solve ──────────────────────────────────────────────

export interface NominalReal { nominal: number; real: number }

export interface ProjectionSummary {
  meetsTarget: boolean
  depletionAge: number | null
  effectiveTargetMonthlyIncomeToday: number
  requiredCapital: NominalReal
  projectedAtRetirement: NominalReal
  fundedRatio: number | null
  shortfall: NominalReal
  surplus: NominalReal
  endingBalance: NominalReal
  blendedReturnRate: number
  netWorthNow: number
  unmetNeedTotal: NominalReal
}

export interface ProjectionYear {
  year: number
  age: number
  phase: string
  incomeNominal: number
  livingExpenseNominal: number
  futureExpenseNominal: number
  liabilityPaymentNominal: number
  netCashFlowNominal: number
  withdrawalNominal: number
  unmetNeedNominal: number
  assetsEndNominal: number
  liabilitiesEndNominal: number
  netWorthEndNominal: number
  deflator: number
  assetsEndReal: number
  netWorthEndReal: number
  savingsPoolEndNominal?: number | null
  byItem?: { planItemId: string; endNominal: number }[] | null
}

export interface PlanWarning { code?: string; planItemId?: string; [k: string]: unknown }

export interface ProjectionResult {
  planId: string
  scenarioId: string | null
  asOfDate: string
  currentAge: number
  retirementAge: number
  lifespanAge: number
  inflationRate: number
  summary: ProjectionSummary
  years: ProjectionYear[]
  warnings: PlanWarning[]
  inputsEcho: {
    includedItems: number
    excludedItems: number
    asOfByItem: { planItemId: string; asOf: string | null; valueSource: string }[]
  }
}

export interface ProjectionRequest {
  overrides?: Overrides | null
  scenarioId?: string | null
  asOfDate?: string | null
}

export interface CompareRequest { includeBase: boolean; scenarioIds: string[]; asOfDate?: string | null }
export interface CompareRun {
  label: string
  scenarioId: string | null
  summary: ProjectionSummary
  years: { year: number; age: number; assetsEndReal: number; assetsEndNominal: number; netWorthEndReal: number }[]
}
export interface CompareDelta {
  scenarioId: string
  vsBase: {
    retirementAge: number
    depletionAgeDelta: number | null
    fundedRatioDelta: number | null
    shortfallRealDelta: number
    requiredCapitalRealDelta: number
    endingBalanceRealDelta: number
  }
}
export interface CompareResult { asOfDate: string; runs: CompareRun[]; deltas: CompareDelta[] }

export interface SolveRequest {
  lever: SolverLever
  baseScenarioId?: string | null
  params?: { asOfDate?: string | null } | null
  saveAsScenario?: { name: string } | null
}
export interface SolveResult {
  lever: string
  status: 'solved' | 'already_met' | 'unreachable'
  value: number | null
  unit: string
  baselineValue: number | null
  iterations: number
  evaluations: number
  tolerance: number
  reason: string | null
  targetReduction?: number | null
  confirmedSummary: ProjectionSummary | null
  closest: { value: number; unmetNeedReal: number } | null
  warnings: PlanWarning[]
  savedScenarioId: string | null
}

// ── Errors ────────────────────────────────────────────────────────────────────

export interface FpError {
  status: number | null
  /** Engine precondition code (DOB_REQUIRED, DOB_IN_FUTURE, DOB_INVALID, HORIZON_INVALID, TOO_MANY_ITEMS) when present. */
  code: string | null
  message: string
  /** Seconds, from the Retry-After header on a 429. */
  retryAfter: number | null
}

/** Friendly fallbacks for engine precondition codes when the server sends no message. */
const ENGINE_CODE_FALLBACKS: Record<string, string> = {
  DOB_INVALID: 'Your date of birth is not valid - please correct it.',
  HORIZON_INVALID: 'The retirement age must be before the planning horizon (life expectancy).',
  TOO_MANY_ITEMS: 'The plan has too many items - please remove some and try again.',
}

/**
 * Normalises any thrown value into an `FpError`. Handles `{detail: "msg"}`,
 * `{detail: {code, message}}` (engine preconditions, 422), FastAPI validation
 * arrays and 429/409/503 specifics. Never echoes request bodies.
 */
export function parseFpError(err: unknown): FpError {
  if (!axios.isAxiosError(err)) {
    return { status: null, code: null, message: 'An unexpected error occurred', retryAfter: null }
  }
  const status = err.response?.status ?? null
  const data = err.response?.data as { detail?: unknown } | undefined
  const detail = data?.detail
  let code: string | null = null
  let message: string
  if (typeof detail === 'string') {
    message = detail
  } else if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const d = detail as { code?: unknown; message?: unknown }
    code = typeof d.code === 'string' ? d.code : null
    message =
      typeof d.message === 'string' && d.message.trim() !== ''
        ? d.message
        : (code && ENGINE_CODE_FALLBACKS[code]) || 'Request failed'
  } else if (Array.isArray(detail)) {
    message =
      detail
        .map(e => (e && typeof e === 'object' && 'msg' in e ? String((e as { msg: unknown }).msg) : ''))
        .filter(Boolean)
        .join('; ') || 'Validation failed'
  } else {
    message = status === null ? 'Network error - please try again' : 'Request failed'
  }
  let retryAfter: number | null = null
  if (status === 429) {
    const raw = (err.response?.headers as Record<string, unknown> | undefined)?.['retry-after']
    const n = Number(raw)
    retryAfter = Number.isFinite(n) && n > 0 ? n : 60
    message = `The solver is busy or requests are coming too quickly - please retry in ${retryAfter} seconds.`
  } else if (status === 503) {
    message = 'The service is busy - please try again shortly.'
  }
  return { status, code, message, retryAfter }
}

// ── Numeric coercion ──────────────────────────────────────────────────────────

const NUMERIC_KEYS = new Set([
  'inflationRate', 'defaultReturnRate', 'currentLivingExpenseMonthly', 'retirementExpenseRatio',
  'retirementExpenseAmountMonthly', 'targetMonthlyIncome', 'effectiveTargetMonthlyIncome',
  'amount', 'effectiveAmount', 'returnRate', 'interestRate', 'monthlyPayment',
  'amountMonthly', 'realGrowthRate',
  'effectiveTargetMonthlyIncomeToday', 'nominal', 'real', 'fundedRatio', 'blendedReturnRate', 'netWorthNow',
  'incomeNominal', 'livingExpenseNominal', 'futureExpenseNominal', 'liabilityPaymentNominal',
  'netCashFlowNominal', 'withdrawalNominal', 'unmetNeedNominal', 'assetsEndNominal', 'liabilitiesEndNominal',
  'netWorthEndNominal', 'deflator', 'assetsEndReal', 'netWorthEndReal', 'savingsPoolEndNominal', 'endNominal',
  'fundedRatioDelta', 'shortfallRealDelta', 'requiredCapitalRealDelta', 'endingBalanceRealDelta',
  'value', 'baselineValue', 'tolerance', 'targetReduction', 'unmetNeedReal',
])

/** Recursively converts numeric-string values under whitelisted keys to numbers. */
export function coerceNumbers<T>(input: T): T {
  const walk = (v: unknown): unknown => {
    if (Array.isArray(v)) return v.map(walk)
    if (v && typeof v === 'object') {
      const out: Record<string, unknown> = {}
      for (const [k, val] of Object.entries(v as Record<string, unknown>)) {
        if (NUMERIC_KEYS.has(k) && typeof val === 'string' && val.trim() !== '' && Number.isFinite(Number(val))) {
          out[k] = Number(val)
        } else {
          out[k] = walk(val)
        }
      }
      return out
    }
    return v
  }
  return walk(input) as T
}

/**
 * Makes an id safe to interpolate into a URL path segment. Percent-encodes
 * reserved characters (so `a/b` or `%2e%2e%2F` cannot add or alter segments) and
 * rejects empty values and the dot segments `.` / `..`, which encodeURIComponent
 * leaves untouched and which a client or proxy may normalise into traversal.
 */
export function encodePathId(id: string): string {
  if (typeof id !== 'string' || id === '' || id === '.' || id === '..') {
    throw new Error('Invalid identifier')
  }
  return encodeURIComponent(id)
}

const get = async <T>(url: string, params?: Record<string, unknown>): Promise<T> => {
  const { data } = await apiClient.get(`${base}${url}`, params ? { params } : undefined)
  return coerceNumbers(data) as T
}
const post = async <T>(url: string, body?: unknown, params?: Record<string, unknown>): Promise<T> => {
  const { data } = await apiClient.post(`${base}${url}`, body, params ? { params } : undefined)
  return coerceNumbers(data) as T
}
const put = async <T>(url: string, body: unknown): Promise<T> => {
  const { data } = await apiClient.put(`${base}${url}`, body)
  return coerceNumbers(data) as T
}
const del = async (url: string): Promise<void> => {
  await apiClient.delete(`${base}${url}`)
}

/** Converts a loaded plan into the PUT payload (used by rename). */
export function planDetailToUpdate(p: PlanDetail, patch: Partial<PlanInput> = {}): PlanUpdateInput {
  return {
    name: p.name,
    description: p.description,
    retirementAge: p.retirementAge,
    lifespanAge: p.lifespanAge,
    inflationRate: p.inflationRate,
    defaultReturnRate: p.defaultReturnRate,
    currentLivingExpenseMonthly: p.currentLivingExpenseMonthly,
    retirementExpenseMode: p.retirementExpenseMode,
    retirementExpenseRatio: p.retirementExpenseRatio,
    retirementExpenseAmountMonthly: p.retirementExpenseAmountMonthly,
    targetMonthlyIncome: p.targetMonthlyIncome,
    rowVersion: p.rowVersion,
    ...patch,
  }
}

export const financialPlanService = {
  // profile
  getProfile: () => get<Profile>('/profile'),
  putProfile: (dateOfBirth: string | null) => put<Profile>('/profile', { dateOfBirth }),

  // expense library
  listTemplates: (opts: { limit?: number; offset?: number; q?: string } = {}) =>
    get<Paged<ExpenseTemplate>>('/expense-templates', { limit: 200, ...opts }),
  createTemplate: (input: ExpenseInput) => post<ExpenseTemplate>('/expense-templates', input),
  updateTemplate: (id: string, input: ExpenseInput) => put<ExpenseTemplate>(`/expense-templates/${encodePathId(id)}`, input),
  deleteTemplate: (id: string) => del(`/expense-templates/${encodePathId(id)}`),

  // plans
  listPlans: (opts: { limit?: number; offset?: number } = {}) =>
    get<Paged<PlanSummary>>('/plans', { limit: 50, ...opts }),
  createPlan: (input: PlanInput) => post<PlanDetail>('/plans', input),
  getPlan: (id: string) => get<PlanDetail>(`/plans/${encodePathId(id)}`),
  updatePlan: (id: string, input: PlanUpdateInput) => put<PlanDetail>(`/plans/${encodePathId(id)}`, input),
  deletePlan: (id: string) => del(`/plans/${encodePathId(id)}`),
  copyPlan: (id: string, body: { name?: string | null; includeScenarios: boolean } = { includeScenarios: true }) =>
    post<PlanDetail>(`/plans/${encodePathId(id)}/copy`, body),
  getTypeRules: (id: string) => get<TypeRule[]>(`/plans/${encodePathId(id)}/type-rules`),
  putTypeRules: (id: string, rules: { itemTypeId: string; included: boolean }[]) =>
    put<TypeRule[]>(`/plans/${encodePathId(id)}/type-rules`, { rules }),

  // items
  listItems: (planId: string) => get<PlanItem[]>(`/plans/${encodePathId(planId)}/items`),
  createItem: (planId: string, input: PlanItemInput) => post<PlanItem>(`/plans/${encodePathId(planId)}/items`, input),
  updateItem: (planId: string, itemId: string, input: PlanItemInput) =>
    put<PlanItem>(`/plans/${encodePathId(planId)}/items/${encodePathId(itemId)}`, input),
  deleteItem: (planId: string, itemId: string) => del(`/plans/${encodePathId(planId)}/items/${encodePathId(itemId)}`),
  importTrackingSet: (planId: string, input: ImportTrackingSetInput) =>
    post<ImportTrackingSetResult>(`/plans/${encodePathId(planId)}/items/import-tracking-set`, input),
  refreshItems: (planId: string) => post<{ updated: number }>(`/plans/${encodePathId(planId)}/items/refresh`),
  freezeItem: (planId: string, itemId: string) => post<PlanItem>(`/plans/${encodePathId(planId)}/items/${encodePathId(itemId)}/freeze`),
  unfreezeItem: (planId: string, itemId: string) => post<PlanItem>(`/plans/${encodePathId(planId)}/items/${encodePathId(itemId)}/unfreeze`),

  // income streams
  listStreams: (planId: string) => get<IncomeStream[]>(`/plans/${encodePathId(planId)}/income-streams`),
  createStream: (planId: string, input: IncomeStreamInput) =>
    post<IncomeStream>(`/plans/${encodePathId(planId)}/income-streams`, input),
  updateStream: (planId: string, id: string, input: IncomeStreamInput) =>
    put<IncomeStream>(`/plans/${encodePathId(planId)}/income-streams/${encodePathId(id)}`, input),
  deleteStream: (planId: string, id: string) => del(`/plans/${encodePathId(planId)}/income-streams/${encodePathId(id)}`),

  // plan expenses
  listExpenses: (planId: string) => get<PlanExpense[]>(`/plans/${encodePathId(planId)}/expenses`),
  createExpense: (planId: string, input: PlanExpenseInput) => post<PlanExpense>(`/plans/${encodePathId(planId)}/expenses`, input),
  updateExpense: (planId: string, id: string, input: PlanExpenseInput) =>
    put<PlanExpense>(`/plans/${encodePathId(planId)}/expenses/${encodePathId(id)}`, input),
  deleteExpense: (planId: string, id: string) => del(`/plans/${encodePathId(planId)}/expenses/${encodePathId(id)}`),
  addExpenseFromTemplate: (planId: string, templateId: string) =>
    post<PlanExpense>(`/plans/${encodePathId(planId)}/expenses/from-template`, { templateId }),
  copyExpensesFromPlan: (planId: string, sourcePlanId: string, expenseIds?: string[]) =>
    post<{ created: number; skipped: number }>(`/plans/${encodePathId(planId)}/expenses/copy-from-plan`, {
      sourcePlanId,
      ...(expenseIds ? { expenseIds } : {}),
    }),
  resyncExpense: (planId: string, id: string) =>
    post<PlanExpense>(`/plans/${encodePathId(planId)}/expenses/${encodePathId(id)}/resync`, { confirm: true }),

  // projection / compare / solve
  project: (planId: string, body: ProjectionRequest = {}, detail?: 'items') =>
    post<ProjectionResult>(`/plans/${encodePathId(planId)}/projection`, body, detail ? { detail } : undefined),
  compare: (planId: string, body: CompareRequest) => post<CompareResult>(`/plans/${encodePathId(planId)}/compare`, body),
  solve: (planId: string, body: SolveRequest) => post<SolveResult>(`/plans/${encodePathId(planId)}/solve`, body),

  // scenarios
  listScenarios: (planId: string) => get<Scenario[]>(`/plans/${encodePathId(planId)}/scenarios`),
  createScenario: (planId: string, input: ScenarioInput) => post<Scenario>(`/plans/${encodePathId(planId)}/scenarios`, input),
  updateScenario: (planId: string, id: string, input: ScenarioInput) =>
    put<Scenario>(`/plans/${encodePathId(planId)}/scenarios/${encodePathId(id)}`, input),
  deleteScenario: (planId: string, id: string) => del(`/plans/${encodePathId(planId)}/scenarios/${encodePathId(id)}`),
}
