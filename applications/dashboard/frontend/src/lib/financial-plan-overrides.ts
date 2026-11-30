/**
 * Scenario override form <-> `Overrides` (schemaVersion 1) conversion and
 * validation. Pure. Percent inputs are shown in % and sent as fractions.
 */

import type { Overrides } from '@/services/financialPlan'
import { fractionToPercentText, numToText, parseNumText, percentTextToFraction } from '@/lib/financial-plan-format'
import { MAX_MONEY, type FormErrors } from '@/lib/financial-plan-forms'

export const MAX_LIST_ENTRIES = 50

export interface AmountRow { planItemId: string; amount: string }
export interface ReturnRow { planItemId: string; returnPct: string }

export interface OverrideFormState {
  retirementAge: string
  extraMonthlySavings: string
  incomeIncreaseMonthly: string
  incomeIncreasePct: string
  livingExpenseReductionPct: string
  debtLumpSums: AmountRow[]
  extraDebtPayments: AmountRow[]
  targetMonthlyIncome: string
  targetReductionPct: string
  returnShiftPct: string
  defaultReturnPct: string
  itemReturns: ReturnRow[]
}

export const EMPTY_OVERRIDE_FORM: OverrideFormState = {
  retirementAge: '',
  extraMonthlySavings: '',
  incomeIncreaseMonthly: '',
  incomeIncreasePct: '',
  livingExpenseReductionPct: '',
  debtLumpSums: [],
  extraDebtPayments: [],
  targetMonthlyIncome: '',
  targetReductionPct: '',
  returnShiftPct: '',
  defaultReturnPct: '',
  itemReturns: [],
}

export function overridesToForm(o: Overrides | null | undefined): OverrideFormState {
  if (!o) return { ...EMPTY_OVERRIDE_FORM }
  return {
    retirementAge: numToText(o.retirementAge),
    extraMonthlySavings: numToText(o.cashFlow?.extraMonthlySavings),
    incomeIncreaseMonthly: numToText(o.cashFlow?.incomeIncreaseMonthly),
    incomeIncreasePct: fractionToPercentText(o.cashFlow?.incomeIncreasePercent),
    livingExpenseReductionPct: fractionToPercentText(o.cashFlow?.livingExpenseReductionPercent),
    debtLumpSums: (o.cashFlow?.debtPaydownLumpSum ?? []).map(r => ({ planItemId: r.planItemId, amount: numToText(r.amount) })),
    extraDebtPayments: (o.cashFlow?.extraMonthlyDebtPayment ?? []).map(r => ({ planItemId: r.planItemId, amount: numToText(r.amount) })),
    targetMonthlyIncome: numToText(o.retirementIncome?.targetMonthlyIncome),
    targetReductionPct: fractionToPercentText(o.retirementIncome?.targetReductionPercent),
    returnShiftPct: fractionToPercentText(o.investmentReturn?.returnShift),
    defaultReturnPct: fractionToPercentText(o.investmentReturn?.defaultReturnRate),
    itemReturns: (o.investmentReturn?.itemReturns ?? []).map(r => ({
      planItemId: r.planItemId, returnPct: fractionToPercentText(r.returnRate),
    })),
  }
}

function money(errors: FormErrors, key: string, text: string, label: string): number | undefined {
  if (text.trim() === '') return undefined
  const n = parseNumText(text)
  if (n === null) { errors[key] = `${label} must be a number`; return undefined }
  if (n < 0 || n > MAX_MONEY) errors[key] = `${label} must be between 0 and 1,000,000,000,000`
  return n
}

function pct(errors: FormErrors, key: string, text: string, label: string, min: number, max: number): number | undefined {
  if (text.trim() === '') return undefined
  const f = percentTextToFraction(text)
  if (f === null) { errors[key] = `${label} must be a number`; return undefined }
  if (f < min / 100 - 1e-9 || f > max / 100 + 1e-9) errors[key] = `${label} must be between ${min}% and ${max}%`
  return f
}

function amountRows(errors: FormErrors, key: string, rows: AmountRow[], label: string) {
  if (rows.length > MAX_LIST_ENTRIES) errors[key] = `At most ${MAX_LIST_ENTRIES} entries`
  const out: { planItemId: string; amount: number }[] = []
  for (const r of rows) {
    const n = parseNumText(r.amount)
    if (!r.planItemId || n === null || n < 0 || n > MAX_MONEY) {
      errors[key] = `${label}: choose an item and enter an amount of 0 or more`
      continue
    }
    out.push({ planItemId: r.planItemId, amount: n })
  }
  if (new Set(rows.map(r => r.planItemId)).size !== rows.length) errors[key] = `${label}: each item may appear only once`
  return out
}

/** Validates the form and builds the wire `Overrides` (empty fields omitted). */
export function formToOverrides(f: OverrideFormState): { errors: FormErrors; overrides: Overrides | null } {
  const errors: FormErrors = {}
  const o: Overrides = { schemaVersion: 1 }

  if (f.retirementAge.trim() !== '') {
    const n = parseNumText(f.retirementAge)
    if (n === null || !Number.isInteger(n) || n < 18 || n > 119) {
      errors.retirementAge = 'Retirement age must be a whole number between 18 and 119'
    } else o.retirementAge = n
  }

  const cash: NonNullable<Overrides['cashFlow']> = {}
  const extraSavings = money(errors, 'extraMonthlySavings', f.extraMonthlySavings, 'Extra monthly savings')
  const incMonthly = money(errors, 'incomeIncreaseMonthly', f.incomeIncreaseMonthly, 'Income increase')
  const incPct = pct(errors, 'incomeIncreasePct', f.incomeIncreasePct, 'Income increase %', 0, 100)
  const reduction = pct(errors, 'livingExpenseReductionPct', f.livingExpenseReductionPct, 'Living expense reduction', 0, 90)
  if (incMonthly !== undefined && incPct !== undefined) {
    errors.incomeIncreasePct = 'Use either a monthly income increase or a percentage, not both'
  }
  if (extraSavings !== undefined) cash.extraMonthlySavings = extraSavings
  if (incMonthly !== undefined) cash.incomeIncreaseMonthly = incMonthly
  if (incPct !== undefined) cash.incomeIncreasePercent = incPct
  if (reduction !== undefined) cash.livingExpenseReductionPercent = reduction
  if (f.debtLumpSums.length) cash.debtPaydownLumpSum = amountRows(errors, 'debtLumpSums', f.debtLumpSums, 'Debt lump sums')
  if (f.extraDebtPayments.length) cash.extraMonthlyDebtPayment = amountRows(errors, 'extraDebtPayments', f.extraDebtPayments, 'Extra debt payments')
  if (Object.keys(cash).length) o.cashFlow = cash

  const income: NonNullable<Overrides['retirementIncome']> = {}
  const target = money(errors, 'targetMonthlyIncome', f.targetMonthlyIncome, 'Target monthly income')
  const targetRed = pct(errors, 'targetReductionPct', f.targetReductionPct, 'Target reduction', 0, 100)
  if (target !== undefined && targetRed !== undefined) {
    errors.targetReductionPct = 'Use either a target amount or a reduction percentage, not both'
  }
  if (target !== undefined) income.targetMonthlyIncome = target
  if (targetRed !== undefined) income.targetReductionPercent = targetRed
  if (Object.keys(income).length) o.retirementIncome = income

  const inv: NonNullable<Overrides['investmentReturn']> = {}
  const shift = pct(errors, 'returnShiftPct', f.returnShiftPct, 'Return shift', -10, 25)
  const defReturn = pct(errors, 'defaultReturnPct', f.defaultReturnPct, 'Default return', -50, 100)
  if (shift !== undefined) inv.returnShift = shift
  if (defReturn !== undefined) inv.defaultReturnRate = defReturn
  if (f.itemReturns.length) {
    if (f.itemReturns.length > MAX_LIST_ENTRIES) errors.itemReturns = `At most ${MAX_LIST_ENTRIES} entries`
    const rows: { planItemId: string; returnRate: number }[] = []
    for (const r of f.itemReturns) {
      const rate = percentTextToFraction(r.returnPct)
      if (!r.planItemId || rate === null || rate < -0.5 - 1e-9 || rate > 1 + 1e-9) {
        errors.itemReturns = 'Per-asset returns: choose an asset and enter a return between -50% and 100%'
        continue
      }
      rows.push({ planItemId: r.planItemId, returnRate: rate })
    }
    if (new Set(f.itemReturns.map(r => r.planItemId)).size !== f.itemReturns.length) {
      errors.itemReturns = 'Per-asset returns: each asset may appear only once'
    }
    inv.itemReturns = rows
  }
  if (Object.keys(inv).length) o.investmentReturn = inv

  return Object.keys(errors).length ? { errors, overrides: null } : { errors, overrides: o }
}

/** True when the overrides change nothing (only schemaVersion). */
export function isEmptyOverrides(o: Overrides): boolean {
  return Object.keys(o).filter(k => k !== 'schemaVersion').length === 0
}

/** Short human labels of the levers a scenario touches (for the list view). */
export function summarizeOverrides(o: Overrides): string[] {
  const out: string[] = []
  if (o.retirementAge !== undefined) out.push(`Retire at ${o.retirementAge}`)
  const c = o.cashFlow
  if (c?.extraMonthlySavings !== undefined) out.push('Extra savings')
  if (c?.incomeIncreaseMonthly !== undefined || c?.incomeIncreasePercent !== undefined) out.push('Income increase')
  if (c?.livingExpenseReductionPercent !== undefined) out.push('Lower living expenses')
  if (c?.debtPaydownLumpSum?.length) out.push('Debt lump sums')
  if (c?.extraMonthlyDebtPayment?.length) out.push('Extra debt payments')
  const r = o.retirementIncome
  if (r?.targetMonthlyIncome !== undefined || r?.targetReductionPercent !== undefined) out.push('Retirement income target')
  const i = o.investmentReturn
  if (i?.returnShift !== undefined || i?.defaultReturnRate !== undefined || i?.itemReturns?.length) out.push('Returns')
  return out
}
