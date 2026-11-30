import { AxiosError, AxiosHeaders } from 'axios'
import type {
  CompareResult, ExpenseTemplate, IncomeStream, PlanDetail, PlanExpense, PlanItem, PlanSummary,
  ProjectionResult, ProjectionSummary, ProjectionYear, Scenario, SolveResult, TypeRule,
} from '@/services/financialPlan'

/** Builds an AxiosError carrying an HTTP status + body (+ optional headers). */
export function apiError(status: number, data: unknown, headers: Record<string, string> = {}): AxiosError {
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    statusText: '',
    data,
    headers: new AxiosHeaders(headers),
    config: { headers: new AxiosHeaders() },
  })
}

export const PLAN_ID = 'plan-1'

export const PLAN_SUMMARY: PlanSummary = {
  id: PLAN_ID, name: 'Retire at 60', description: 'Main plan', retirementAge: 60, lifespanAge: 90, rowVersion: 3,
  trackingSetId: null, createdAt: '2026-11-01T00:00:00Z', updatedAt: '2026-11-20T00:00:00Z',
}

export const PLAN: PlanDetail = {
  id: PLAN_ID, name: 'Retire at 60', description: 'Main plan', retirementAge: 60, lifespanAge: 90,
  inflationRate: 0.03, defaultReturnRate: 0.05, currentLivingExpenseMonthly: 50000,
  retirementExpenseMode: 'ratio', retirementExpenseRatio: 0.7, retirementExpenseAmountMonthly: null,
  targetMonthlyIncome: null, rowVersion: 3, trackingSetId: null, effectiveTargetMonthlyIncome: 35000,
  counts: { items: 2, streams: 1, expenses: 1, scenarios: 1 },
  typeRules: [{ itemTypeId: 'type-1', label: 'Stocks', included: true }],
  createdAt: '2026-11-01T00:00:00Z', updatedAt: '2026-11-20T00:00:00Z',
}

export const RULES: TypeRule[] = [
  { itemTypeId: 'type-1', label: 'Stocks', included: true, slug: 'stocks', countsAsProperty: false },
  { itemTypeId: 'type-2', label: 'House', included: false, slug: 'house', countsAsProperty: true },
]

export const ASSET: PlanItem = {
  id: 'item-1', planId: PLAN_ID, kind: 'asset', name: 'SET Portfolio', source: 'tracking', trackingItemId: 'ti-1',
  itemTypeId: 'type-1', itemType: { id: 'type-1', label: 'Stocks' }, amount: 1000000, isFrozen: false, frozenAsOf: null,
  returnRate: 0.06, interestRate: null, monthlyPayment: null, remainingTermMonths: null, isLiquid: true,
  withdrawalPriority: 100, includeOverride: null, orderIndex: 0, effectiveAmount: 1200000, asOf: '2026-Q3',
  valueSource: 'live', linkBroken: false, included: true, createdAt: '', updatedAt: '',
}

export const MANUAL_ASSET: PlanItem = {
  ...ASSET, id: 'item-3', name: 'Cash box', source: 'manual', trackingItemId: null, itemTypeId: null, itemType: null,
  amount: 50000, effectiveAmount: 50000, asOf: null, valueSource: 'manual',
}

export const LIABILITY: PlanItem = {
  ...ASSET, id: 'item-2', kind: 'liability', name: 'Mortgage', source: 'manual', trackingItemId: null,
  itemTypeId: 'type-2', itemType: { id: 'type-2', label: 'House' }, amount: 300000, effectiveAmount: 300000,
  returnRate: null, interestRate: 0.04, monthlyPayment: 15000, remainingTermMonths: 120, asOf: null,
  valueSource: 'manual', included: false,
}

export const STREAM: IncomeStream = {
  id: 'stream-1', planId: PLAN_ID, name: 'Salary', amountMonthly: 80000, startAge: null, endMode: 'retirement',
  endAge: null, realGrowthRate: 0.01, orderIndex: 0, createdAt: '', updatedAt: '',
}

export const TEMPLATE: ExpenseTemplate = {
  id: 'tpl-1', name: 'Tuition', category: 'education', amount: 200000, kind: 'recurring', startYear: 2030,
  endYear: 2034, frequency: 'annual', intervalYears: null, realGrowthRate: 0.02, note: null, createdAt: '', updatedAt: '',
}

export const PLAN_EXPENSE: PlanExpense = {
  ...TEMPLATE, id: 'exp-1', planId: PLAN_ID, sourceExpenseId: 'tpl-1', enabled: true, syncedAt: null, outOfSync: false,
  amount: 150000,
}

export const SCENARIO: Scenario = {
  id: 'sc-1', planId: PLAN_ID, name: 'Save more', description: null,
  overrides: { schemaVersion: 1, cashFlow: { extraMonthlySavings: 5000 } }, hasMissingItemRefs: false,
  createdAt: '', updatedAt: '',
}

export const SUMMARY: ProjectionSummary = {
  meetsTarget: false, depletionAge: 82, effectiveTargetMonthlyIncomeToday: 35000,
  requiredCapital: { nominal: 12000000, real: 9000000 }, projectedAtRetirement: { nominal: 8000000, real: 6000000 },
  fundedRatio: 0.66, shortfall: { nominal: 4000000, real: 3000000 }, surplus: { nominal: 0, real: 0 },
  endingBalance: { nominal: 0, real: 0 }, blendedReturnRate: 0.055, netWorthNow: 2500000,
  unmetNeedTotal: { nominal: 100, real: 80 },
}

export function makeYears(): ProjectionYear[] {
  return [50, 55, 60, 70, 80, 90].map((age, i) => ({
    year: 2026 + (age - 50), age, phase: age < 60 ? 'accumulation' : 'retirement',
    incomeNominal: 960000, livingExpenseNominal: 600000, futureExpenseNominal: 0, liabilityPaymentNominal: 0,
    netCashFlowNominal: 360000, withdrawalNominal: 0, unmetNeedNominal: 0,
    assetsEndNominal: 1000000 * (i + 1), liabilitiesEndNominal: 0, netWorthEndNominal: 1000000 * (i + 1),
    deflator: 1.5, assetsEndReal: 600000 * (i + 1), netWorthEndReal: 600000 * (i + 1),
  }))
}

export const PROJECTION: ProjectionResult = {
  planId: PLAN_ID, scenarioId: null, asOfDate: '2026-11-30', currentAge: 50, retirementAge: 60, lifespanAge: 90,
  inflationRate: 0.03, summary: SUMMARY, years: makeYears(), warnings: [{ code: 'NO_ASSETS' }],
  inputsEcho: { includedItems: 2, excludedItems: 1, asOfByItem: [] },
}

export const COMPARE: CompareResult = {
  asOfDate: '2026-11-30',
  runs: [
    { label: 'Base plan', scenarioId: null, summary: SUMMARY,
      years: makeYears().map(y => ({ year: y.year, age: y.age, assetsEndReal: y.assetsEndReal, assetsEndNominal: y.assetsEndNominal, netWorthEndReal: y.netWorthEndReal })) },
    { label: 'Save more', scenarioId: 'sc-1', summary: { ...SUMMARY, meetsTarget: true, depletionAge: null },
      years: makeYears().map(y => ({ year: y.year, age: y.age, assetsEndReal: y.assetsEndReal * 1.2, assetsEndNominal: y.assetsEndNominal * 1.2, netWorthEndReal: y.netWorthEndReal * 1.2 })) },
  ],
  deltas: [{ scenarioId: 'sc-1', vsBase: { retirementAge: 60, depletionAgeDelta: null, fundedRatioDelta: 0.34,
    shortfallRealDelta: -3000000, requiredCapitalRealDelta: 0, endingBalanceRealDelta: 500000 } }],
}

export const SOLVED: SolveResult = {
  lever: 'retirement_age', status: 'solved', value: 63, unit: 'age', baselineValue: 60, iterations: 7, evaluations: 9,
  tolerance: 1, reason: null, confirmedSummary: { ...SUMMARY, meetsTarget: true }, closest: null, warnings: [], savedScenarioId: null,
}
