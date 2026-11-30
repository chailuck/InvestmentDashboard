import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { PlansList } from '../PlansList'
import { financialPlanService as svc } from '@/services/financialPlan'
import { PLAN, PLAN_SUMMARY, apiError } from './fixtures'

const mockPush = vi.fn()
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: mockPush, replace: vi.fn(), back: vi.fn() }),
  usePathname: () => '/financial-plan/plans',
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}))
vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())

const s = vi.mocked(svc)
const list = (items = [PLAN_SUMMARY]) => ({ items, total: items.length, limit: 50, offset: 0 })

beforeEach(() => {
  vi.clearAllMocks()
  s.listPlans.mockResolvedValue(list())
  s.getProfile.mockResolvedValue({ dateOfBirth: '1990-01-01', currentAge: 36 })
})

describe('PlansList', () => {
  it('lists plans with open link and per-plan actions', async () => {
    render(<PlansList />)
    const link = await screen.findByRole('link', { name: 'Retire at 60' })
    expect(link).toHaveAttribute('href', '/financial-plan/plans/plan-1')
    expect(screen.getByText(/Retire at 60 - plan to 90/)).toBeInTheDocument()
    for (const n of ['Rename', 'Copy', 'Delete']) {
      expect(screen.getByRole('button', { name: `${n} Retire at 60` })).toBeInTheDocument()
    }
    expect(screen.queryByText(/before running projections/i)).not.toBeInTheDocument()
  })

  it('shows the empty state CTA and the DOB prerequisite banner', async () => {
    s.listPlans.mockResolvedValue(list([]))
    s.getProfile.mockResolvedValue({ dateOfBirth: null, currentAge: null })
    render(<PlansList />)
    expect(await screen.findByText('No plans yet.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create your first plan' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Personal Facts' })).toHaveAttribute('href', '/financial-plan/profile')
  })

  it('shows an error with retry when loading fails', async () => {
    s.listPlans.mockRejectedValue(apiError(500, { detail: 'db down' }))
    render(<PlansList />)
    // 5xx is retried once (1s backoff) by the hook before the error surfaces.
    expect(await screen.findByRole('alert', {}, { timeout: 4000 })).toHaveTextContent('db down')
    s.listPlans.mockResolvedValue(list())
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('link', { name: 'Retire at 60' })).toBeInTheDocument()
  })

  it('validates the create form, then creates and navigates to the plan', async () => {
    s.createPlan.mockResolvedValue({ ...PLAN, id: 'new-plan' })
    render(<PlansList />)
    await screen.findByRole('link', { name: 'Retire at 60' })
    await userEvent.click(screen.getByRole('button', { name: /New plan/ }))

    const dialog = screen.getByRole('dialog', { name: 'New plan' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create plan' }))
    expect(within(dialog).getByText('Plan name is required')).toBeInTheDocument()
    expect(s.createPlan).not.toHaveBeenCalled()

    await userEvent.type(within(dialog).getByLabelText('Plan name'), 'Early exit')
    await userEvent.clear(within(dialog).getByLabelText('Lifespan age'))
    await userEvent.type(within(dialog).getByLabelText('Lifespan age'), '55')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create plan' }))
    expect(within(dialog).getByText(/greater than retirement age/i)).toBeInTheDocument()

    await userEvent.clear(within(dialog).getByLabelText('Lifespan age'))
    await userEvent.type(within(dialog).getByLabelText('Lifespan age'), '95')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create plan' }))
    await waitFor(() => expect(s.createPlan).toHaveBeenCalled())
    expect(s.createPlan.mock.calls[0][0]).toMatchObject({ name: 'Early exit', retirementAge: 60, lifespanAge: 95, inflationRate: 0.03 })
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/financial-plan/plans/new-plan'))
  })

  it('surfaces a server error in the create dialog and keeps it open', async () => {
    s.createPlan.mockRejectedValue(apiError(409, { detail: 'Plan limit reached' }))
    render(<PlansList />)
    await screen.findByRole('link', { name: 'Retire at 60' })
    await userEvent.click(screen.getByRole('button', { name: /New plan/ }))
    const dialog = screen.getByRole('dialog')
    await userEvent.type(within(dialog).getByLabelText('Plan name'), 'X')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create plan' }))
    expect(await within(dialog).findByText(/Plan limit reached/)).toBeInTheDocument()
    expect(mockPush).not.toHaveBeenCalled()
  })

  it('renames a plan via a read-modify-write that carries the row version', async () => {
    s.getPlan.mockResolvedValue(PLAN)
    s.updatePlan.mockResolvedValue({ ...PLAN, name: 'Renamed' })
    render(<PlansList />)
    await userEvent.click(await screen.findByRole('button', { name: 'Rename Retire at 60' }))
    const dialog = screen.getByRole('dialog', { name: 'Rename plan' })
    const input = within(dialog).getByLabelText('Plan name')
    await userEvent.clear(input)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Rename' }))
    expect(within(dialog).getByText('Name is required')).toBeInTheDocument()
    await userEvent.type(input, 'Renamed')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Rename' }))
    await waitFor(() => expect(s.updatePlan).toHaveBeenCalled())
    expect(s.updatePlan.mock.calls[0][0]).toBe('plan-1')
    expect(s.updatePlan.mock.calls[0][1]).toMatchObject({ name: 'Renamed', rowVersion: 3, retirementAge: 60 })
  })

  it('copies a plan with the scenarios option and navigates to the copy', async () => {
    s.copyPlan.mockResolvedValue({ ...PLAN, id: 'copy-1' })
    render(<PlansList />)
    await userEvent.click(await screen.findByRole('button', { name: 'Copy Retire at 60' }))
    const dialog = screen.getByRole('dialog', { name: 'Copy plan' })
    expect(within(dialog).getByLabelText('Plan name')).toHaveValue('Retire at 60 (copy)')
    await userEvent.click(within(dialog).getByLabelText('Include scenarios'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Copy' }))
    await waitFor(() => expect(s.copyPlan).toHaveBeenCalledWith('plan-1', { name: 'Retire at 60 (copy)', includeScenarios: false }))
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/financial-plan/plans/copy-1'))
  })

  it('deleting requires typing the plan name', async () => {
    s.deletePlan.mockResolvedValue(undefined)
    render(<PlansList />)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Retire at 60' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete plan' })
    const confirm = within(dialog).getByRole('button', { name: 'Delete' })
    expect(confirm).toBeDisabled()
    await userEvent.type(within(dialog).getByLabelText(/to confirm/i), 'Retire at 60')
    await userEvent.click(confirm)
    await waitFor(() => expect(s.deletePlan).toHaveBeenCalledWith('plan-1'))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('keeps the delete dialog open and shows the error when delete fails', async () => {
    s.deletePlan.mockRejectedValue(apiError(404, { detail: 'Plan not found' }))
    render(<PlansList />)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Retire at 60' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.type(within(dialog).getByLabelText(/to confirm/i), 'Retire at 60')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    expect(await within(dialog).findByText('Plan not found')).toBeInTheDocument()
  })
})
