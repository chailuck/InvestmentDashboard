import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { PlanWorkspace, PLAN_TABS, parseTab } from '../PlanWorkspace'
import { financialPlanService as svc } from '@/services/financialPlan'
import { PLAN, PLAN_ID, apiError } from './fixtures'

const mockReplace = vi.fn()
let search = ''
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: mockReplace, back: vi.fn() }),
  usePathname: () => '/financial-plan/plans/plan-1',
  useSearchParams: () => new URLSearchParams(search),
  useParams: () => ({}),
}))
vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())
vi.mock('../AssumptionsTab', () => ({ AssumptionsTab: () => <div>assumptions-stub</div> }))
vi.mock('../AssetsTab', () => ({ AssetsTab: () => <div>assets-stub</div> }))
vi.mock('../IncomeExpensesTab', () => ({ IncomeExpensesTab: () => <div>income-stub</div> }))
vi.mock('../ProjectionTab', () => ({ ProjectionTab: () => <div>projection-stub</div> }))
vi.mock('../ScenariosTab', () => ({ ScenariosTab: () => <div>scenarios-stub</div> }))

const s = vi.mocked(svc)

beforeEach(() => {
  vi.clearAllMocks()
  search = ''
  s.getPlan.mockResolvedValue(PLAN)
})

describe('PlanWorkspace', () => {
  it('shows the five tabs and defaults to Assumptions & Target', async () => {
    render(<PlanWorkspace planId={PLAN_ID} />)
    expect(await screen.findByRole('heading', { name: 'Retire at 60' })).toBeInTheDocument()
    const tabs = screen.getAllByRole('tab')
    expect(tabs.map(t => t.textContent)).toEqual([
      'Assumptions & Target', 'Assets & Liabilities', 'Income & Expenses', 'Projection', 'Scenarios & Compare',
    ])
    expect(screen.getByRole('tab', { name: 'Assumptions & Target' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('assumptions-stub')).toBeInTheDocument()
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', 'fp-tab-assumptions')
  })

  it.each([
    ['assets', 'assets-stub'],
    ['income-expenses', 'income-stub'],
    ['projection', 'projection-stub'],
    ['scenarios', 'scenarios-stub'],
  ])('renders the %s panel from ?tab=', async (tab, stub) => {
    search = `tab=${tab}`
    render(<PlanWorkspace planId={PLAN_ID} />)
    expect(await screen.findByText(stub)).toBeInTheDocument()
    expect(screen.queryByText('assumptions-stub')).not.toBeInTheDocument()
  })

  it('falls back to the first tab for an unknown ?tab=', async () => {
    search = 'tab=bogus'
    render(<PlanWorkspace planId={PLAN_ID} />)
    expect(await screen.findByText('assumptions-stub')).toBeInTheDocument()
    expect(parseTab('bogus')).toBe('assumptions')
    expect(parseTab(null)).toBe('assumptions')
    expect(PLAN_TABS).toHaveLength(5)
  })

  it('clicking a tab writes it to the query string', async () => {
    render(<PlanWorkspace planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('tab', { name: 'Projection' }))
    expect(mockReplace).toHaveBeenCalledWith('/financial-plan/plans/plan-1?tab=projection')
  })

  it('supports arrow-key / Home / End navigation with roving tabindex', async () => {
    search = 'tab=assets'
    render(<PlanWorkspace planId={PLAN_ID} />)
    const selected = await screen.findByRole('tab', { name: 'Assets & Liabilities' })
    expect(selected).toHaveAttribute('tabindex', '0')
    expect(screen.getByRole('tab', { name: 'Projection' })).toHaveAttribute('tabindex', '-1')
    selected.focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(mockReplace).toHaveBeenLastCalledWith(expect.stringContaining('tab=income-expenses'))
    await userEvent.keyboard('{End}')
    expect(mockReplace).toHaveBeenLastCalledWith(expect.stringContaining('tab=scenarios'))
    await userEvent.keyboard('{Home}')
    expect(mockReplace).toHaveBeenLastCalledWith(expect.stringContaining('tab=assumptions'))
    await userEvent.keyboard('{ArrowLeft}')
    expect(mockReplace).toHaveBeenLastCalledWith(expect.stringContaining('tab=scenarios'))
  })

  it('shows loading then an error with a link back when the plan cannot load', async () => {
    s.getPlan.mockRejectedValue(apiError(404, { detail: 'Plan not found' }))
    render(<PlanWorkspace planId={PLAN_ID} />)
    expect(screen.getByRole('status')).toHaveTextContent(/loading plan/i)
    expect(await screen.findByRole('alert')).toHaveTextContent('Plan not found')
    expect(screen.getByRole('link', { name: /All plans/ })).toHaveAttribute('href', '/financial-plan/plans')
  })
})
