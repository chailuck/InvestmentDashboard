import { describe, it, expect } from 'vitest'
import {
  DEFAULT_EXPENSE_FORM, DEFAULT_ITEM_FORM, DEFAULT_PLAN_FORM, DEFAULT_STREAM_FORM, expenseToForm, itemToForm,
  planToForm, streamToForm, toTemplateInput, validateDob, validateExpenseForm, validateItemForm, validatePlanForm,
  validateStreamForm,
} from '@/lib/financial-plan-forms'
import { ASSET, LIABILITY, PLAN, PLAN_EXPENSE, STREAM } from '@/components/financial-plan/__tests__/fixtures'

const validPlan = { ...DEFAULT_PLAN_FORM, name: 'My plan' }

describe('validatePlanForm', () => {
  it('builds a wire payload with fractions for percentages', () => {
    const { payload, errors } = validatePlanForm(validPlan)
    expect(errors).toEqual({})
    expect(payload).toMatchObject({
      name: 'My plan', retirementAge: 60, lifespanAge: 90, inflationRate: 0.03, defaultReturnRate: 0.05,
      retirementExpenseMode: 'ratio', retirementExpenseRatio: 0.7, targetMonthlyIncome: null, description: null,
    })
  })

  it('requires a name', () => {
    expect(validatePlanForm({ ...validPlan, name: '  ' }).errors.name).toMatch(/required/)
  })

  it('rejects out-of-range ages and lifespan <= retirement', () => {
    expect(validatePlanForm({ ...validPlan, retirementAge: '17' }).errors.retirementAge).toBeDefined()
    expect(validatePlanForm({ ...validPlan, retirementAge: '60.5' }).errors.retirementAge).toBeDefined()
    expect(validatePlanForm({ ...validPlan, lifespanAge: '29' }).errors.lifespanAge).toBeDefined()
    expect(validatePlanForm({ ...validPlan, retirementAge: '70', lifespanAge: '70' }).errors.lifespanAge).toMatch(/greater/)
  })

  it('rejects out-of-range rates and negative money', () => {
    expect(validatePlanForm({ ...validPlan, inflationPct: '31' }).errors.inflationPct).toBeDefined()
    expect(validatePlanForm({ ...validPlan, defaultReturnPct: '-51' }).errors.defaultReturnPct).toBeDefined()
    expect(validatePlanForm({ ...validPlan, currentLivingExpenseMonthly: '-1' }).errors.currentLivingExpenseMonthly).toBeDefined()
    expect(validatePlanForm({ ...validPlan, currentLivingExpenseMonthly: 'abc' }).errors.currentLivingExpenseMonthly).toMatch(/number/)
  })

  it('requires an amount in amount mode and a ratio in ratio mode', () => {
    expect(validatePlanForm({ ...validPlan, retirementExpenseMode: 'amount', retirementExpenseAmountMonthly: '' })
      .errors.retirementExpenseAmountMonthly).toBeDefined()
    expect(validatePlanForm({ ...validPlan, retirementExpenseRatioPct: '' }).errors.retirementExpenseRatioPct).toBeDefined()
    const ok = validatePlanForm({ ...validPlan, retirementExpenseMode: 'amount', retirementExpenseAmountMonthly: '30000' })
    expect(ok.payload?.retirementExpenseAmountMonthly).toBe(30000)
  })

  it('rejects an over-long description', () => {
    expect(validatePlanForm({ ...validPlan, description: 'x'.repeat(5001) }).errors.description).toBeDefined()
  })

  it('round-trips a server plan through planToForm', () => {
    const { payload } = validatePlanForm(planToForm(PLAN))
    expect(payload).toMatchObject({ retirementAge: 60, inflationRate: 0.03, retirementExpenseRatio: 0.7 })
  })
})

describe('validateItemForm', () => {
  it('asset payload keeps return rate and drops liability fields', () => {
    const { payload } = validateItemForm({ ...DEFAULT_ITEM_FORM, name: 'Fund', amount: '100', returnRatePct: '6' })
    expect(payload).toMatchObject({ kind: 'asset', returnRate: 0.06, interestRate: null, monthlyPayment: null, includeOverride: null })
  })

  it('liability payload keeps interest/payment/term', () => {
    const { payload } = validateItemForm({
      ...DEFAULT_ITEM_FORM, kind: 'liability', name: 'Loan', amount: '100', interestRatePct: '4',
      monthlyPayment: '10', remainingTermMonths: '12', include: 'exclude',
    })
    expect(payload).toMatchObject({ kind: 'liability', interestRate: 0.04, monthlyPayment: 10, remainingTermMonths: 12, includeOverride: false, returnRate: null })
  })

  it('validates name, amount, term and priority', () => {
    const bad = validateItemForm({ ...DEFAULT_ITEM_FORM, kind: 'liability', name: '', amount: '-5', remainingTermMonths: '0', withdrawalPriority: '40000' })
    expect(bad.payload).toBeNull()
    expect(Object.keys(bad.errors).sort()).toEqual(['amount', 'name', 'remainingTermMonths', 'withdrawalPriority'])
  })

  it('itemToForm maps include override both ways', () => {
    expect(itemToForm({ ...ASSET, includeOverride: true }).include).toBe('include')
    expect(itemToForm({ ...ASSET, includeOverride: false }).include).toBe('exclude')
    expect(itemToForm(ASSET).include).toBe('default')
    expect(itemToForm(LIABILITY).interestRatePct).toBe('4')
  })
})

describe('validateStreamForm', () => {
  it('requires endAge when ending at an age, greater than start', () => {
    expect(validateStreamForm({ ...DEFAULT_STREAM_FORM, name: 'Pension', endMode: 'age' }).errors.endAge).toBeDefined()
    expect(validateStreamForm({ ...DEFAULT_STREAM_FORM, name: 'Pension', endMode: 'age', startAge: '60', endAge: '60' }).errors.endAge).toMatch(/greater/)
    const ok = validateStreamForm({ ...DEFAULT_STREAM_FORM, name: 'Pension', endMode: 'age', startAge: '60', endAge: '75', growthPct: '1' })
    expect(ok.payload).toMatchObject({ endMode: 'age', endAge: 75, startAge: 60, realGrowthRate: 0.01 })
  })

  it('clears endAge for non-age modes and round-trips', () => {
    const { payload } = validateStreamForm({ ...streamToForm(STREAM) })
    expect(payload).toMatchObject({ endMode: 'retirement', endAge: null, amountMonthly: 80000, startAge: null })
  })
})

describe('validateExpenseForm', () => {
  const base = { ...DEFAULT_EXPENSE_FORM, name: 'Car', amount: '900000', startYear: '2030' }

  it('one-time clears recurring fields', () => {
    const { payload } = validateExpenseForm({ ...base, endYear: '2040', frequency: 'monthly' })
    expect(payload).toMatchObject({ kind: 'one_time', endYear: null, frequency: null, intervalYears: null })
  })

  it('recurring requires endYear >= startYear', () => {
    expect(validateExpenseForm({ ...base, kind: 'recurring', endYear: '' }).errors.endYear).toBeDefined()
    expect(validateExpenseForm({ ...base, kind: 'recurring', endYear: '2029' }).errors.endYear).toMatch(/on or after/)
    expect(validateExpenseForm({ ...base, kind: 'recurring', endYear: '2035' }).payload?.frequency).toBe('annual')
  })

  it('every_n_years requires an interval of 2..50', () => {
    const f = { ...base, kind: 'recurring' as const, endYear: '2050', frequency: 'every_n_years' as const }
    expect(validateExpenseForm({ ...f, intervalYears: '1' }).errors.intervalYears).toBeDefined()
    expect(validateExpenseForm({ ...f, intervalYears: '5' }).payload?.intervalYears).toBe(5)
  })

  it('validates note length and year range', () => {
    expect(validateExpenseForm({ ...base, note: 'x'.repeat(2001) }).errors.note).toBeDefined()
    expect(validateExpenseForm({ ...base, startYear: '1800' }).errors.startYear).toBeDefined()
  })

  it('expenseToForm / toTemplateInput', () => {
    const form = expenseToForm(PLAN_EXPENSE)
    expect(form.enabled).toBe(true)
    expect(form.growthPct).toBe('2')
    const { payload } = validateExpenseForm(form)
    expect(toTemplateInput(payload!)).not.toHaveProperty('enabled')
    expect(expenseToForm({ ...PLAN_EXPENSE, enabled: false }).enabled).toBe(false)
  })
})

describe('validateDob', () => {
  const today = new Date('2026-11-30T00:00:00')
  it('accepts blank and past dates', () => {
    expect(validateDob('', today)).toBeNull()
    expect(validateDob('1990-05-17', today)).toBeNull()
  })
  it('rejects malformed, future and ancient dates', () => {
    expect(validateDob('17/05/1990', today)).toMatch(/valid/)
    expect(validateDob('1990-13-45', today)).toMatch(/valid/)
    expect(validateDob('2030-01-01', today)).toMatch(/future/)
    expect(validateDob('1850-01-01', today)).toMatch(/1900/)
  })
})
