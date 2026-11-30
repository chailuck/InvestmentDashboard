import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import IndexPage from '../page'
import PlansPage from '../plans/page'
import PlanDetailPage from '../plans/[planId]/page'
import ExpensesPage from '../expenses/page'
import ProfilePage from '../profile/page'

const ID1 = '3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b'
const ID2 = '9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d'
const mockRedirect = vi.fn()
let params: { planId?: string | string[] } = { planId: ID1 }

vi.mock('next/navigation', () => ({
  redirect: (url: string) => mockRedirect(url),
  useParams: () => params,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
}))
vi.mock('@/components/financial-plan/PlansList', () => ({ PlansList: () => <div>plans-list</div> }))
vi.mock('@/components/financial-plan/PlanWorkspace', () => ({
  PlanWorkspace: ({ planId }: { planId: string }) => <div>workspace-{planId}</div>,
}))
vi.mock('@/components/financial-plan/ExpenseLibrary', () => ({ ExpenseLibrary: () => <div>expense-library</div> }))
vi.mock('@/components/financial-plan/ProfileForm', () => ({ ProfileForm: () => <div>profile-form</div> }))

beforeEach(() => {
  vi.clearAllMocks()
  params = { planId: ID1 }
})

describe('financial-plan route pages', () => {
  it('the index redirects to the plans list', () => {
    IndexPage()
    expect(mockRedirect).toHaveBeenCalledWith('/financial-plan/plans')
  })

  it('renders the plans, expenses and profile pages', () => {
    render(<><PlansPage /><ExpensesPage /><ProfilePage /></>)
    expect(screen.getByText('plans-list')).toBeInTheDocument()
    expect(screen.getByText('expense-library')).toBeInTheDocument()
    expect(screen.getByText('profile-form')).toBeInTheDocument()
  })

  it('passes the route planId to the workspace', () => {
    render(<PlanDetailPage />)
    expect(screen.getByText(`workspace-${ID1}`)).toBeInTheDocument()
  })

  it('handles an array param and a missing param', () => {
    params = { planId: [ID2] }
    const { unmount } = render(<PlanDetailPage />)
    expect(screen.getByText(`workspace-${ID2}`)).toBeInTheDocument()
    unmount()
    params = {}
    const { container } = render(<PlanDetailPage />)
    expect(container).toBeEmptyDOMElement()
  })

  it.each(['p-1', '..', '%2e%2e%2F', '../../admin', '3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b/x'])(
    'renders the not-found state and never mounts the workspace for invalid id %s',
    bad => {
      params = { planId: bad }
      render(<PlanDetailPage />)
      expect(screen.getByText('Plan not found.')).toBeInTheDocument()
      expect(screen.queryByText(/^workspace-/)).not.toBeInTheDocument()
      expect(screen.getByRole('link', { name: /back to plans/i })).toHaveAttribute('href', '/financial-plan/plans')
    },
  )
})
