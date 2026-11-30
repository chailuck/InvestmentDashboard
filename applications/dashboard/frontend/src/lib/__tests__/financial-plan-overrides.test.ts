import { describe, it, expect } from 'vitest'
import {
  EMPTY_OVERRIDE_FORM, formToOverrides, isEmptyOverrides, overridesToForm, summarizeOverrides,
} from '@/lib/financial-plan-overrides'
import type { Overrides } from '@/services/financialPlan'

describe('formToOverrides', () => {
  it('omits blank fields and yields an empty override set', () => {
    const { overrides, errors } = formToOverrides(EMPTY_OVERRIDE_FORM)
    expect(errors).toEqual({})
    expect(overrides).toEqual({ schemaVersion: 1 })
    expect(isEmptyOverrides(overrides!)).toBe(true)
  })

  it('converts percents to fractions and builds nested levers', () => {
    const { overrides } = formToOverrides({
      ...EMPTY_OVERRIDE_FORM, retirementAge: '58', extraMonthlySavings: '5000', livingExpenseReductionPct: '10',
      targetReductionPct: '15', returnShiftPct: '1.5', defaultReturnPct: '4',
      debtLumpSums: [{ planItemId: 'l1', amount: '100000' }],
      itemReturns: [{ planItemId: 'a1', returnPct: '7' }],
    })
    expect(overrides).toEqual({
      schemaVersion: 1, retirementAge: 58,
      cashFlow: { extraMonthlySavings: 5000, livingExpenseReductionPercent: 0.1, debtPaydownLumpSum: [{ planItemId: 'l1', amount: 100000 }] },
      retirementIncome: { targetReductionPercent: 0.15 },
      investmentReturn: { returnShift: 0.015, defaultReturnRate: 0.04, itemReturns: [{ planItemId: 'a1', returnRate: 0.07 }] },
    })
    expect(isEmptyOverrides(overrides!)).toBe(false)
  })

  it('enforces the mutually exclusive pairs', () => {
    const a = formToOverrides({ ...EMPTY_OVERRIDE_FORM, incomeIncreaseMonthly: '1000', incomeIncreasePct: '5' })
    expect(a.overrides).toBeNull()
    expect(a.errors.incomeIncreasePct).toMatch(/not both/)
    const b = formToOverrides({ ...EMPTY_OVERRIDE_FORM, targetMonthlyIncome: '30000', targetReductionPct: '5' })
    expect(b.errors.targetReductionPct).toMatch(/not both/)
  })

  it('validates ranges', () => {
    const { errors } = formToOverrides({
      ...EMPTY_OVERRIDE_FORM, retirementAge: '17', livingExpenseReductionPct: '95', returnShiftPct: '30',
      extraMonthlySavings: '-1', incomeIncreasePct: 'abc', defaultReturnPct: '101',
    })
    expect(Object.keys(errors).sort()).toEqual([
      'defaultReturnPct', 'extraMonthlySavings', 'incomeIncreasePct', 'livingExpenseReductionPct', 'retirementAge', 'returnShiftPct',
    ])
  })

  it('validates list rows (missing item, duplicates, bad amounts, caps)', () => {
    expect(formToOverrides({ ...EMPTY_OVERRIDE_FORM, debtLumpSums: [{ planItemId: '', amount: '5' }] }).errors.debtLumpSums).toBeDefined()
    expect(formToOverrides({ ...EMPTY_OVERRIDE_FORM, extraDebtPayments: [{ planItemId: 'x', amount: '' }] }).errors.extraDebtPayments).toBeDefined()
    expect(formToOverrides({
      ...EMPTY_OVERRIDE_FORM, debtLumpSums: [{ planItemId: 'x', amount: '1' }, { planItemId: 'x', amount: '2' }],
    }).errors.debtLumpSums).toMatch(/only once/)
    expect(formToOverrides({
      ...EMPTY_OVERRIDE_FORM, itemReturns: [{ planItemId: 'x', returnPct: '150' }],
    }).errors.itemReturns).toBeDefined()
    expect(formToOverrides({
      ...EMPTY_OVERRIDE_FORM, itemReturns: [{ planItemId: 'x', returnPct: '5' }, { planItemId: 'x', returnPct: '6' }],
    }).errors.itemReturns).toMatch(/only once/)
    const many = Array.from({ length: 51 }, (_, i) => ({ planItemId: `i${i}`, amount: '1' }))
    expect(formToOverrides({ ...EMPTY_OVERRIDE_FORM, debtLumpSums: many }).errors.debtLumpSums).toMatch(/At most 50/)
    const manyR = Array.from({ length: 51 }, (_, i) => ({ planItemId: `i${i}`, returnPct: '1' }))
    expect(formToOverrides({ ...EMPTY_OVERRIDE_FORM, itemReturns: manyR }).errors.itemReturns).toMatch(/At most 50/)
  })
})

describe('overridesToForm / summarizeOverrides', () => {
  const o: Overrides = {
    schemaVersion: 1, retirementAge: 55,
    cashFlow: { incomeIncreasePercent: 0.05, extraMonthlyDebtPayment: [{ planItemId: 'l', amount: 100 }] },
    retirementIncome: { targetMonthlyIncome: 40000 },
    investmentReturn: { itemReturns: [{ planItemId: 'a', returnRate: 0.08 }] },
  }

  it('round-trips through the form', () => {
    expect(formToOverrides(overridesToForm(o)).overrides).toEqual(o)
  })

  it('handles null input', () => {
    expect(overridesToForm(null)).toEqual(EMPTY_OVERRIDE_FORM)
  })

  it('summarises touched levers', () => {
    expect(summarizeOverrides(o)).toEqual(['Retire at 55', 'Income increase', 'Extra debt payments', 'Retirement income target', 'Returns'])
    expect(summarizeOverrides({ schemaVersion: 1, cashFlow: { extraMonthlySavings: 1, livingExpenseReductionPercent: 0.1, debtPaydownLumpSum: [{ planItemId: 'x', amount: 1 }] } }))
      .toEqual(['Extra savings', 'Lower living expenses', 'Debt lump sums'])
    expect(summarizeOverrides({ schemaVersion: 1 })).toEqual([])
  })
})
