import { describe, it, expect, vi, beforeEach } from 'vitest'
import { AxiosError } from 'axios'
import {
  coerceNumbers, encodePathId, financialPlanService as svc, parseFpError, planDetailToUpdate,
} from '@/services/financialPlan'
import { apiClient } from '@/services/api'
import { PLAN, apiError } from '@/components/financial-plan/__tests__/fixtures'

vi.mock('@/services/api', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))

const get = vi.mocked(apiClient.get)
const post = vi.mocked(apiClient.post)
const put = vi.mocked(apiClient.put)
const del = vi.mocked(apiClient.delete)
const B = '/tracking/financial-plan'

beforeEach(() => vi.clearAllMocks())

describe('financialPlanService - paths and payloads', () => {
  it('profile', async () => {
    get.mockResolvedValueOnce({ data: { dateOfBirth: '1990-01-01', currentAge: 36 } })
    expect(await svc.getProfile()).toEqual({ dateOfBirth: '1990-01-01', currentAge: 36 })
    expect(get).toHaveBeenCalledWith(`${B}/profile`, undefined)
    put.mockResolvedValueOnce({ data: { dateOfBirth: null, currentAge: null } })
    await svc.putProfile(null)
    expect(put).toHaveBeenCalledWith(`${B}/profile`, { dateOfBirth: null })
  })

  it('plans CRUD + copy + type rules', async () => {
    get.mockResolvedValue({ data: { items: [], total: 0, limit: 50, offset: 0 } })
    await svc.listPlans()
    expect(get).toHaveBeenCalledWith(`${B}/plans`, { params: { limit: 50 } })
    post.mockResolvedValue({ data: PLAN })
    await svc.createPlan({ name: 'x' } as never)
    expect(post).toHaveBeenCalledWith(`${B}/plans`, { name: 'x' }, undefined)
    await svc.copyPlan('p1', { name: 'c', includeScenarios: false })
    expect(post).toHaveBeenCalledWith(`${B}/plans/p1/copy`, { name: 'c', includeScenarios: false }, undefined)
    put.mockResolvedValue({ data: PLAN })
    await svc.updatePlan('p1', planDetailToUpdate(PLAN))
    expect(put.mock.calls[0][0]).toBe(`${B}/plans/p1`)
    expect(put.mock.calls[0][1]).toMatchObject({ rowVersion: 3, name: 'Retire at 60' })
    await svc.deletePlan('p1')
    expect(del).toHaveBeenCalledWith(`${B}/plans/p1`)
    get.mockResolvedValue({ data: [] })
    await svc.getTypeRules('p1')
    expect(get).toHaveBeenLastCalledWith(`${B}/plans/p1/type-rules`, undefined)
    put.mockResolvedValue({ data: [] })
    await svc.putTypeRules('p1', [{ itemTypeId: 't', included: false }])
    expect(put).toHaveBeenLastCalledWith(`${B}/plans/p1/type-rules`, { rules: [{ itemTypeId: 't', included: false }] })
  })

  it('items: import / freeze / unfreeze / refresh / delete', async () => {
    post.mockResolvedValue({ data: { created: 1, skipped: 0, items: [], updated: 2 } })
    await svc.importTrackingSet('p', { trackingSetId: 's', mode: 'frozen', skipExisting: true })
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/items/import-tracking-set`, { trackingSetId: 's', mode: 'frozen', skipExisting: true }, undefined)
    await svc.freezeItem('p', 'i')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/items/i/freeze`, undefined, undefined)
    await svc.unfreezeItem('p', 'i')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/items/i/unfreeze`, undefined, undefined)
    expect((await svc.refreshItems('p')).updated).toBe(2)
    await svc.deleteItem('p', 'i')
    expect(del).toHaveBeenLastCalledWith(`${B}/plans/p/items/i`)
    get.mockResolvedValue({ data: [] })
    await svc.listItems('p')
    put.mockResolvedValue({ data: {} })
    await svc.updateItem('p', 'i', {} as never)
    expect(put).toHaveBeenLastCalledWith(`${B}/plans/p/items/i`, {})
    await svc.createItem('p', {} as never)
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/items`, {}, undefined)
  })

  it('streams, expenses, templates, scenarios', async () => {
    get.mockResolvedValue({ data: [] })
    post.mockResolvedValue({ data: {} })
    put.mockResolvedValue({ data: {} })
    await svc.listStreams('p'); await svc.createStream('p', {} as never); await svc.updateStream('p', 's', {} as never); await svc.deleteStream('p', 's')
    expect(del).toHaveBeenLastCalledWith(`${B}/plans/p/income-streams/s`)
    await svc.listExpenses('p'); await svc.createExpense('p', {} as never); await svc.updateExpense('p', 'e', {} as never); await svc.deleteExpense('p', 'e')
    await svc.addExpenseFromTemplate('p', 't')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/expenses/from-template`, { templateId: 't' }, undefined)
    await svc.copyExpensesFromPlan('p', 'src')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/expenses/copy-from-plan`, { sourcePlanId: 'src' }, undefined)
    await svc.copyExpensesFromPlan('p', 'src', ['e1'])
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/expenses/copy-from-plan`, { sourcePlanId: 'src', expenseIds: ['e1'] }, undefined)
    await svc.resyncExpense('p', 'e')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/expenses/e/resync`, { confirm: true }, undefined)
    await svc.listTemplates({ q: 'car' })
    expect(get).toHaveBeenLastCalledWith(`${B}/expense-templates`, { params: { limit: 200, q: 'car' } })
    await svc.createTemplate({} as never); await svc.updateTemplate('t', {} as never); await svc.deleteTemplate('t')
    expect(del).toHaveBeenLastCalledWith(`${B}/expense-templates/t`)
    await svc.listScenarios('p'); await svc.createScenario('p', {} as never); await svc.updateScenario('p', 's', {} as never); await svc.deleteScenario('p', 's')
    expect(del).toHaveBeenLastCalledWith(`${B}/plans/p/scenarios/s`)
  })

  it('projection (with and without detail), compare, solve', async () => {
    post.mockResolvedValue({ data: {} })
    await svc.project('p', { scenarioId: 's' })
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/projection`, { scenarioId: 's' }, undefined)
    await svc.project('p', {}, 'items')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/projection`, {}, { params: { detail: 'items' } })
    await svc.compare('p', { includeBase: true, scenarioIds: [] })
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/compare`, { includeBase: true, scenarioIds: [] }, undefined)
    await svc.solve('p', { lever: 'retirement_age' })
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/solve`, { lever: 'retirement_age' }, undefined)
  })
})

describe('coerceNumbers', () => {
  it('coerces whitelisted numeric strings deeply and leaves everything else', () => {
    const out = coerceNumbers({
      name: '123', amount: '1500.50', nested: [{ returnRate: '0.05', label: '9' }],
      summary: { requiredCapital: { nominal: '10', real: '8' }, depletionAge: null },
    })
    expect(out).toEqual({
      name: '123', amount: 1500.5, nested: [{ returnRate: 0.05, label: '9' }],
      summary: { requiredCapital: { nominal: 10, real: 8 }, depletionAge: null },
    })
  })

  it('does not coerce blank or non-numeric strings and handles primitives', () => {
    expect(coerceNumbers({ amount: '', value: 'abc' })).toEqual({ amount: '', value: 'abc' })
    expect(coerceNumbers(null)).toBeNull()
    expect(coerceNumbers(5)).toBe(5)
  })

  it('is applied to service responses', async () => {
    get.mockResolvedValueOnce({ data: { ...PLAN, inflationRate: '0.04' } })
    expect((await svc.getPlan('p')).inflationRate).toBe(0.04)
  })
})

describe('parseFpError', () => {
  it('handles plain string detail', () => {
    expect(parseFpError(apiError(404, { detail: 'Plan not found' }))).toEqual({
      status: 404, code: null, message: 'Plan not found', retryAfter: null,
    })
  })

  it.each(['DOB_REQUIRED', 'DOB_IN_FUTURE', 'HORIZON_INVALID', 'TOO_MANY_ITEMS'])('extracts engine code %s', code => {
    const e = parseFpError(apiError(422, { detail: { code, message: 'nope' } }))
    expect(e).toMatchObject({ status: 422, code, message: 'nope' })
  })

  it.each([
    ['DOB_INVALID', /date of birth is not valid/i],
    ['HORIZON_INVALID', /retirement age must be before/i],
    ['TOO_MANY_ITEMS', /too many items/i],
  ])('falls back to a friendly message for %s without a server message', (code, re) => {
    expect(parseFpError(apiError(422, { detail: { code } })).message).toMatch(re)
    expect(parseFpError(apiError(422, { detail: { code, message: '  ' } })).message).toMatch(re)
    expect(parseFpError(apiError(422, { detail: { code: 'OTHER' } })).message).toBe('Request failed')
  })

  it('joins FastAPI validation arrays', () => {
    const e = parseFpError(apiError(422, { detail: [{ msg: 'a is bad' }, { msg: 'b is bad' }] }))
    expect(e.message).toBe('a is bad; b is bad')
    expect(parseFpError(apiError(422, { detail: [] })).message).toBe('Validation failed')
  })

  it('429 uses Retry-After (default 60)', () => {
    const e = parseFpError(apiError(429, { detail: 'slow down' }, { 'retry-after': '30' }))
    expect(e.retryAfter).toBe(30)
    expect(e.message).toMatch(/30 seconds/)
    expect(parseFpError(apiError(429, {})).retryAfter).toBe(60)
  })

  it('503 gives a friendly busy message', () => {
    expect(parseFpError(apiError(503, { detail: 'x' })).message).toMatch(/busy - please try again shortly/)
    expect(parseFpError(apiError(429, {})).message).toMatch(/solver is busy/)
  })

  it('handles missing bodies, network errors and non-axios errors', () => {
    expect(parseFpError(apiError(500, {})).message).toBe('Request failed')
    const net = new AxiosError('Network Error')
    expect(parseFpError(net)).toMatchObject({ status: null, message: expect.stringMatching(/network/i) })
    expect(parseFpError(new Error('x')).message).toBe('An unexpected error occurred')
    expect(parseFpError(apiError(400, { detail: { code: 5 } })).message).toBe('Request failed')
  })
})

describe('path-id safety', () => {
  it('encodePathId leaves normal ids unchanged and encodes reserved characters', () => {
    expect(encodePathId('3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b')).toBe('3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b')
    expect(encodePathId('a/b?c#d')).toBe('a%2Fb%3Fc%23d')
    expect(encodePathId('%2e%2e%2F')).toBe('%252e%252e%252F')
  })

  it.each(['', '.', '..'])('encodePathId rejects %j', bad => {
    expect(() => encodePathId(bad)).toThrow('Invalid identifier')
  })

  it('every service method encodes ids and rejects dot segments before any request', async () => {
    get.mockResolvedValue({ data: {} })
    post.mockResolvedValue({ data: {} })
    put.mockResolvedValue({ data: {} })
    del.mockResolvedValue({ data: {} })
    await svc.getPlan('../x')
    expect(get).toHaveBeenLastCalledWith(`${B}/plans/..%2Fx`, undefined)
    await svc.listItems('a/b')
    expect(get).toHaveBeenLastCalledWith(`${B}/plans/a%2Fb/items`, undefined)
    await svc.deleteItem('p', 'i/../j')
    expect(del).toHaveBeenLastCalledWith(`${B}/plans/p/items/i%2F..%2Fj`)
    await svc.freezeItem('p', '%2e%2e')
    expect(post).toHaveBeenLastCalledWith(`${B}/plans/p/items/%252e%252e/freeze`, undefined, undefined)
    await svc.updateTemplate('t/1', {} as never)
    expect(put).toHaveBeenLastCalledWith(`${B}/expense-templates/t%2F1`, {})
    await svc.deleteTemplate('t?x')
    expect(del).toHaveBeenLastCalledWith(`${B}/expense-templates/t%3Fx`)
    vi.clearAllMocks()
    expect(() => svc.getPlan('..')).toThrow('Invalid identifier')
    expect(() => svc.deleteScenario('p', '.')).toThrow('Invalid identifier')
    expect(() => svc.deletePlan('')).toThrow('Invalid identifier')
    expect(get).not.toHaveBeenCalled()
    expect(del).not.toHaveBeenCalled()
  })
})
