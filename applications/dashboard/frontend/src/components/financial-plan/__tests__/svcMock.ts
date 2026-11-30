import { vi } from 'vitest'

/**
 * Factory for `vi.mock('@/services/financialPlan', ...)`: keeps the real pure
 * helpers (parseFpError, coerceNumbers...) and replaces every
 * `financialPlanService` method with a vi.fn().
 */
export async function buildServiceMock() {
  const actual = await vi.importActual<typeof import('@/services/financialPlan')>('@/services/financialPlan')
  const service = Object.fromEntries(Object.keys(actual.financialPlanService).map(k => [k, vi.fn()]))
  return { ...actual, financialPlanService: service }
}
