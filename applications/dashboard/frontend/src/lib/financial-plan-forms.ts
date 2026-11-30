/**
 * Form state <-> API payload conversion and client-side validation for the
 * Personal Financial Plan module. Pure (no React / I/O).
 *
 * Form state is held as strings so partially-typed input survives; percent
 * fields are shown in % and converted to fractions for the wire. Validation
 * mirrors the backend's limits for fast feedback; the server stays
 * authoritative.
 */

import type {
  ExpenseCategory,
  ExpenseFrequency,
  ExpenseInput,
  ExpenseKind,
  ExpenseMode,
  ExpenseTemplate,
  IncomeStream,
  IncomeStreamInput,
  PlanDetail,
  PlanExpense,
  PlanExpenseInput,
  PlanInput,
  PlanItem,
  PlanItemInput,
} from '@/services/financialPlan'
import { fractionToPercentText, numToText, parseNumText, percentTextToFraction } from '@/lib/financial-plan-format'

export type FormErrors = Record<string, string>

export const MAX_MONEY = 1_000_000_000_000

const isInt = (n: number) => Number.isInteger(n)

function checkMoney(errors: FormErrors, key: string, text: string, label: string, required = true): number | null {
  const n = parseNumText(text)
  if (n === null) {
    if (required || text.trim() !== '') errors[key] = `${label} must be a number`
    return null
  }
  if (n < 0 || n > MAX_MONEY) errors[key] = `${label} must be between 0 and 1,000,000,000,000`
  return n
}

function checkPercent(
  errors: FormErrors, key: string, text: string, label: string, min: number, max: number, required = true,
): number | null {
  const f = percentTextToFraction(text)
  if (f === null) {
    if (required || text.trim() !== '') errors[key] = `${label} must be a number`
    return null
  }
  if (f < min / 100 - 1e-9 || f > max / 100 + 1e-9) errors[key] = `${label} must be between ${min}% and ${max}%`
  return f
}

function checkInt(
  errors: FormErrors, key: string, text: string, label: string, min: number, max: number, required = true,
): number | null {
  const n = parseNumText(text)
  if (n === null) {
    if (required || text.trim() !== '') errors[key] = `${label} must be a whole number`
    return null
  }
  if (!isInt(n) || n < min || n > max) errors[key] = `${label} must be a whole number between ${min} and ${max}`
  return n
}

function checkName(errors: FormErrors, name: string, label = 'Name') {
  const t = name.trim()
  if (!t) errors.name = `${label} is required`
  else if (t.length > 255) errors.name = `${label} must be at most 255 characters`
}

// ── Plan assumptions ──────────────────────────────────────────────────────────

export interface PlanFormState {
  name: string
  description: string
  retirementAge: string
  lifespanAge: string
  inflationPct: string
  defaultReturnPct: string
  currentLivingExpenseMonthly: string
  retirementExpenseMode: ExpenseMode
  retirementExpenseRatioPct: string
  retirementExpenseAmountMonthly: string
  targetMonthlyIncome: string
}

export const DEFAULT_PLAN_FORM: PlanFormState = {
  name: '',
  description: '',
  retirementAge: '60',
  lifespanAge: '90',
  inflationPct: '3',
  defaultReturnPct: '5',
  currentLivingExpenseMonthly: '0',
  retirementExpenseMode: 'ratio',
  retirementExpenseRatioPct: '70',
  retirementExpenseAmountMonthly: '',
  targetMonthlyIncome: '',
}

export function planToForm(p: PlanDetail): PlanFormState {
  return {
    name: p.name,
    description: p.description ?? '',
    retirementAge: String(p.retirementAge),
    lifespanAge: String(p.lifespanAge),
    inflationPct: fractionToPercentText(p.inflationRate),
    defaultReturnPct: fractionToPercentText(p.defaultReturnRate),
    currentLivingExpenseMonthly: numToText(p.currentLivingExpenseMonthly),
    retirementExpenseMode: p.retirementExpenseMode,
    retirementExpenseRatioPct: fractionToPercentText(p.retirementExpenseRatio),
    retirementExpenseAmountMonthly: numToText(p.retirementExpenseAmountMonthly),
    targetMonthlyIncome: numToText(p.targetMonthlyIncome),
  }
}

export function validatePlanForm(f: PlanFormState): { errors: FormErrors; payload: PlanInput | null } {
  const errors: FormErrors = {}
  checkName(errors, f.name, 'Plan name')
  if (f.description.length > 5000) errors.description = 'Description must be at most 5000 characters'
  const retirementAge = checkInt(errors, 'retirementAge', f.retirementAge, 'Retirement age', 18, 100)
  const lifespanAge = checkInt(errors, 'lifespanAge', f.lifespanAge, 'Lifespan age', 30, 120)
  if (retirementAge !== null && lifespanAge !== null && !errors.retirementAge && !errors.lifespanAge
    && lifespanAge <= retirementAge) {
    errors.lifespanAge = 'Lifespan age must be greater than retirement age'
  }
  const inflationRate = checkPercent(errors, 'inflationPct', f.inflationPct, 'Inflation', -5, 30)
  const defaultReturnRate = checkPercent(errors, 'defaultReturnPct', f.defaultReturnPct, 'Default return', -50, 100)
  const current = checkMoney(errors, 'currentLivingExpenseMonthly', f.currentLivingExpenseMonthly, 'Current living expense')
  const ratio = f.retirementExpenseMode === 'ratio'
    ? checkPercent(errors, 'retirementExpenseRatioPct', f.retirementExpenseRatioPct, 'Retirement expense ratio', 0, 500)
    : percentTextToFraction(f.retirementExpenseRatioPct) ?? 0.7
  const amount = f.retirementExpenseMode === 'amount'
    ? checkMoney(errors, 'retirementExpenseAmountMonthly', f.retirementExpenseAmountMonthly, 'Retirement expense amount')
    : checkMoney(errors, 'retirementExpenseAmountMonthly', f.retirementExpenseAmountMonthly, 'Retirement expense amount', false)
  const target = checkMoney(errors, 'targetMonthlyIncome', f.targetMonthlyIncome, 'Target monthly income', false)

  if (Object.keys(errors).length > 0) return { errors, payload: null }
  return {
    errors,
    payload: {
      name: f.name.trim(),
      description: f.description.trim() || null,
      retirementAge: retirementAge!,
      lifespanAge: lifespanAge!,
      inflationRate: inflationRate!,
      defaultReturnRate: defaultReturnRate!,
      currentLivingExpenseMonthly: current!,
      retirementExpenseMode: f.retirementExpenseMode,
      retirementExpenseRatio: ratio!,
      retirementExpenseAmountMonthly: amount,
      targetMonthlyIncome: target,
    },
  }
}

// ── Plan item (asset / liability) ─────────────────────────────────────────────

export type IncludeChoice = 'default' | 'include' | 'exclude'

export interface ItemFormState {
  kind: 'asset' | 'liability'
  name: string
  amount: string
  returnRatePct: string
  interestRatePct: string
  monthlyPayment: string
  remainingTermMonths: string
  isLiquid: boolean
  withdrawalPriority: string
  itemTypeId: string
  include: IncludeChoice
}

export const DEFAULT_ITEM_FORM: ItemFormState = {
  kind: 'asset',
  name: '',
  amount: '0',
  returnRatePct: '',
  interestRatePct: '',
  monthlyPayment: '',
  remainingTermMonths: '',
  isLiquid: true,
  withdrawalPriority: '100',
  itemTypeId: '',
  include: 'default',
}

export function itemToForm(i: PlanItem): ItemFormState {
  return {
    kind: i.kind,
    name: i.name,
    amount: numToText(i.amount),
    returnRatePct: fractionToPercentText(i.returnRate),
    interestRatePct: fractionToPercentText(i.interestRate),
    monthlyPayment: numToText(i.monthlyPayment),
    remainingTermMonths: numToText(i.remainingTermMonths),
    isLiquid: i.isLiquid,
    withdrawalPriority: String(i.withdrawalPriority),
    itemTypeId: i.itemTypeId ?? '',
    include: i.includeOverride === true ? 'include' : i.includeOverride === false ? 'exclude' : 'default',
  }
}

export function validateItemForm(f: ItemFormState): { errors: FormErrors; payload: PlanItemInput | null } {
  const errors: FormErrors = {}
  checkName(errors, f.name)
  const amount = checkMoney(errors, 'amount', f.amount, 'Amount')
  const priority = checkInt(errors, 'withdrawalPriority', f.withdrawalPriority, 'Withdrawal priority', 0, 32767)
  let returnRate: number | null = null
  let interestRate: number | null = null
  let monthlyPayment: number | null = null
  let term: number | null = null
  if (f.kind === 'asset') {
    returnRate = checkPercent(errors, 'returnRatePct', f.returnRatePct, 'Return rate', -50, 100, false)
  } else {
    interestRate = checkPercent(errors, 'interestRatePct', f.interestRatePct, 'Interest rate', 0, 100, false)
    monthlyPayment = checkMoney(errors, 'monthlyPayment', f.monthlyPayment, 'Monthly payment', false)
    term = checkInt(errors, 'remainingTermMonths', f.remainingTermMonths, 'Remaining term (months)', 1, 1200, false)
  }
  if (Object.keys(errors).length > 0) return { errors, payload: null }
  return {
    errors,
    payload: {
      kind: f.kind,
      name: f.name.trim(),
      amount: amount!,
      returnRate: f.kind === 'asset' ? returnRate : null,
      interestRate: f.kind === 'liability' ? interestRate : null,
      monthlyPayment: f.kind === 'liability' ? monthlyPayment : null,
      remainingTermMonths: f.kind === 'liability' ? term : null,
      isLiquid: f.isLiquid,
      withdrawalPriority: priority!,
      itemTypeId: f.itemTypeId || null,
      includeOverride: f.include === 'default' ? null : f.include === 'include',
    },
  }
}

// ── Income stream ─────────────────────────────────────────────────────────────

export interface StreamFormState {
  name: string
  amountMonthly: string
  startAge: string
  endMode: 'retirement' | 'age' | 'lifespan'
  endAge: string
  growthPct: string
}

export const DEFAULT_STREAM_FORM: StreamFormState = {
  name: '', amountMonthly: '0', startAge: '', endMode: 'retirement', endAge: '', growthPct: '0',
}

export function streamToForm(s: IncomeStream): StreamFormState {
  return {
    name: s.name,
    amountMonthly: numToText(s.amountMonthly),
    startAge: numToText(s.startAge),
    endMode: s.endMode,
    endAge: numToText(s.endAge),
    growthPct: fractionToPercentText(s.realGrowthRate),
  }
}

export function validateStreamForm(f: StreamFormState): { errors: FormErrors; payload: IncomeStreamInput | null } {
  const errors: FormErrors = {}
  checkName(errors, f.name)
  const amount = checkMoney(errors, 'amountMonthly', f.amountMonthly, 'Monthly amount')
  const start = checkInt(errors, 'startAge', f.startAge, 'Start age', 0, 120, false)
  const end = f.endMode === 'age' ? checkInt(errors, 'endAge', f.endAge, 'End age', 0, 120) : null
  if (f.endMode === 'age' && start !== null && end !== null && !errors.endAge && end <= start) {
    errors.endAge = 'End age must be greater than start age'
  }
  const growth = checkPercent(errors, 'growthPct', f.growthPct || '0', 'Real growth', -50, 50)
  if (Object.keys(errors).length > 0) return { errors, payload: null }
  return {
    errors,
    payload: {
      name: f.name.trim(),
      amountMonthly: amount!,
      startAge: start,
      endMode: f.endMode,
      endAge: f.endMode === 'age' ? end : null,
      realGrowthRate: growth!,
    },
  }
}

// ── Expense (template or plan snapshot) ───────────────────────────────────────

export interface ExpenseFormState {
  name: string
  category: ExpenseCategory
  amount: string
  kind: ExpenseKind
  startYear: string
  endYear: string
  frequency: ExpenseFrequency
  intervalYears: string
  growthPct: string
  note: string
  enabled: boolean
}

export const DEFAULT_EXPENSE_FORM: ExpenseFormState = {
  name: '',
  category: 'other',
  amount: '0',
  kind: 'one_time',
  startYear: String(new Date().getFullYear()),
  endYear: '',
  frequency: 'annual',
  intervalYears: '',
  growthPct: '0',
  note: '',
  enabled: true,
}

export const EXPENSE_CATEGORIES: { value: ExpenseCategory; label: string }[] = [
  { value: 'education', label: 'Education' },
  { value: 'housing', label: 'Housing' },
  { value: 'health', label: 'Health' },
  { value: 'travel', label: 'Travel' },
  { value: 'family', label: 'Family' },
  { value: 'vehicle', label: 'Vehicle' },
  { value: 'other', label: 'Other' },
]

export function expenseToForm(e: ExpenseTemplate | PlanExpense): ExpenseFormState {
  return {
    name: e.name,
    category: e.category,
    amount: numToText(e.amount),
    kind: e.kind,
    startYear: String(e.startYear),
    endYear: numToText(e.endYear),
    frequency: e.frequency ?? 'annual',
    intervalYears: numToText(e.intervalYears),
    growthPct: fractionToPercentText(e.realGrowthRate),
    note: e.note ?? '',
    enabled: 'enabled' in e ? e.enabled : true,
  }
}

export function validateExpenseForm(f: ExpenseFormState): { errors: FormErrors; payload: PlanExpenseInput | null } {
  const errors: FormErrors = {}
  checkName(errors, f.name)
  const amount = checkMoney(errors, 'amount', f.amount, 'Amount')
  const startYear = checkInt(errors, 'startYear', f.startYear, 'Start year', 1900, 2200)
  const growth = checkPercent(errors, 'growthPct', f.growthPct || '0', 'Real growth', -50, 50)
  if (f.note.length > 2000) errors.note = 'Note must be at most 2000 characters'
  let endYear: number | null = null
  let interval: number | null = null
  if (f.kind === 'recurring') {
    endYear = checkInt(errors, 'endYear', f.endYear, 'End year', 1900, 2200)
    if (startYear !== null && endYear !== null && !errors.endYear && !errors.startYear && endYear < startYear) {
      errors.endYear = 'End year must be on or after the start year'
    }
    if (f.frequency === 'every_n_years') {
      interval = checkInt(errors, 'intervalYears', f.intervalYears, 'Interval (years)', 2, 50)
    }
  }
  if (Object.keys(errors).length > 0) return { errors, payload: null }
  const recurring = f.kind === 'recurring'
  return {
    errors,
    payload: {
      name: f.name.trim(),
      category: f.category,
      amount: amount!,
      kind: f.kind,
      startYear: startYear!,
      endYear: recurring ? endYear : null,
      frequency: recurring ? f.frequency : null,
      intervalYears: recurring && f.frequency === 'every_n_years' ? interval : null,
      realGrowthRate: growth!,
      note: f.note.trim() || null,
      enabled: f.enabled,
    },
  }
}

/** Strips the plan-only `enabled` flag for the template (library) endpoints. */
export function toTemplateInput(p: PlanExpenseInput): ExpenseInput {
  const rest: Partial<PlanExpenseInput> = { ...p }
  delete rest.enabled
  return rest as ExpenseInput
}

// ── Profile ───────────────────────────────────────────────────────────────────

/** Returns an error message for a DOB string (YYYY-MM-DD) or null when valid/blank. */
export function validateDob(value: string, today: Date = new Date()): string | null {
  if (!value) return null
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return 'Enter a valid date'
  const d = new Date(`${value}T00:00:00`)
  if (Number.isNaN(d.getTime())) return 'Enter a valid date'
  if (d.getTime() > today.getTime()) return 'Date of birth cannot be in the future'
  if (d.getFullYear() < 1900) return 'Date of birth must be after 1900'
  return null
}
