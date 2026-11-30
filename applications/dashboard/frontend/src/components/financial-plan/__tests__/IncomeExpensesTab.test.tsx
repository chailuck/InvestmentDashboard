import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { IncomeExpensesTab, describeStreamEnd } from '../IncomeExpensesTab'
import { financialPlanService as svc } from '@/services/financialPlan'
import { PLAN, PLAN_EXPENSE, PLAN_ID, PLAN_SUMMARY, STREAM, TEMPLATE, apiError } from './fixtures'

vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())

const s = vi.mocked(svc)
const page = <T,>(items: T[]) => ({ items, total: items.length, limit: 200, offset: 0 })

beforeEach(() => {
  vi.clearAllMocks()
  s.listStreams.mockResolvedValue([STREAM])
  s.listExpenses.mockResolvedValue([PLAN_EXPENSE])
  s.listTemplates.mockResolvedValue(page([TEMPLATE]))
  s.listPlans.mockResolvedValue(page([PLAN_SUMMARY, { ...PLAN_SUMMARY, id: 'plan-2', name: 'Other plan' }]))
})

describe('IncomeExpensesTab - income', () => {
  it('lists streams with start/end descriptions', async () => {
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText('Salary')).toBeInTheDocument()
    expect(screen.getByText('until retirement')).toBeInTheDocument()
    expect(screen.getByText('now')).toBeInTheDocument()
    expect(describeStreamEnd({ endMode: 'age', endAge: 70 })).toBe('until age 70')
    expect(describeStreamEnd({ endMode: 'lifespan', endAge: null })).toBe('until end of plan')
  })

  it('adds an income stream with end-age validation', async () => {
    s.createStream.mockResolvedValue(STREAM)
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Add income/ }))
    const dialog = screen.getByRole('dialog', { name: 'Add income' })
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Pension')
    await userEvent.clear(within(dialog).getByLabelText('Monthly amount (THB)'))
    await userEvent.type(within(dialog).getByLabelText('Monthly amount (THB)'), '20000')
    await userEvent.type(within(dialog).getByLabelText('Starts at age'), '65')
    await userEvent.selectOptions(within(dialog).getByLabelText('Ends'), 'age')
    await userEvent.type(within(dialog).getByLabelText('End age'), '60')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(within(dialog).getByText('End age must be greater than start age')).toBeInTheDocument()
    await userEvent.clear(within(dialog).getByLabelText('End age'))
    await userEvent.type(within(dialog).getByLabelText('End age'), '85')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.createStream).toHaveBeenCalled())
    expect(s.createStream.mock.calls[0][1]).toMatchObject({ name: 'Pension', amountMonthly: 20000, startAge: 65, endMode: 'age', endAge: 85 })
  })

  it('edits and deletes a stream; shows server errors', async () => {
    s.updateStream.mockRejectedValue(apiError(400, { detail: 'endAge must be greater than startAge' }))
    s.deleteStream.mockResolvedValue(undefined)
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Salary' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit income' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(dialog).findByText('endAge must be greater than startAge')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))

    await userEvent.click(screen.getByRole('button', { name: 'Delete Salary' }))
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(s.deleteStream).toHaveBeenCalledWith(PLAN_ID, 'stream-1'))
  })

  it('shows empty and error states for income', async () => {
    s.listStreams.mockResolvedValue([])
    const { unmount } = render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText(/No income streams yet/)).toBeInTheDocument()
    unmount()
    s.listStreams.mockRejectedValue(apiError(403, { detail: 'No income access' }))
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText('No income access')).toBeInTheDocument()
  })
})

describe('IncomeExpensesTab - expenses', () => {
  it('lists plan expense snapshots', async () => {
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText('Tuition')).toBeInTheDocument()
    expect(screen.getByText('฿150,000')).toBeInTheDocument()
    expect(screen.queryByText('Library changed')).not.toBeInTheDocument()
  })

  it('adds from the library (template -> plan snapshot copy)', async () => {
    s.addExpenseFromTemplate.mockResolvedValue(PLAN_EXPENSE)
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Add from library/ }))
    const dialog = screen.getByRole('dialog', { name: 'Add from library' })
    expect(await within(dialog).findByText('Tuition')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add Tuition to plan' }))
    await waitFor(() => expect(s.addExpenseFromTemplate).toHaveBeenCalledWith(PLAN_ID, 'tpl-1'))
  })

  it('library dialog handles empty library and load errors', async () => {
    s.listTemplates.mockResolvedValue(page([]))
    const { unmount } = render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Add from library/ }))
    expect(await screen.findByText(/library is empty/i)).toBeInTheDocument()
    unmount()
    s.listTemplates.mockRejectedValue(apiError(500, { detail: 'lib down' }))
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Add from library/ }))
    expect(await within(screen.getByRole('dialog')).findByText('lib down', {}, { timeout: 4000 })).toBeInTheDocument()
  })

  it('copies expenses from another plan, excluding the current plan from the choices', async () => {
    s.copyExpensesFromPlan.mockResolvedValue({ created: 2, skipped: 1 })
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Copy from another plan/ }))
    const dialog = screen.getByRole('dialog')
    const select = await within(dialog).findByLabelText('Source plan')
    expect(within(select).getAllByRole('option').map(o => o.textContent)).toEqual(['Other plan'])
    await userEvent.click(within(dialog).getByRole('button', { name: 'Copy expenses' }))
    await waitFor(() => expect(s.copyExpensesFromPlan).toHaveBeenCalledWith(PLAN_ID, 'plan-2', undefined))
  })

  it('copy dialog explains when there are no other plans', async () => {
    s.listPlans.mockResolvedValue(page([PLAN_SUMMARY]))
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Copy from another plan/ }))
    expect(await screen.findByText(/no other plans/i)).toBeInTheDocument()
  })

  it('out-of-sync snapshots show a badge and a resync dialog with the differences', async () => {
    s.listExpenses.mockResolvedValue([{ ...PLAN_EXPENSE, outOfSync: true }])
    s.resyncExpense.mockResolvedValue(PLAN_EXPENSE)
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText('Library changed')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Resync Tuition from library' }))
    const dialog = await screen.findByRole('dialog', { name: /Resync/ })
    // amount differs (150,000 in plan vs 200,000 in library); name does not
    await waitFor(() => expect(within(dialog).getByRole('table')).toBeInTheDocument())
    const rows = within(dialog).getAllByRole('row')
    expect(rows).toHaveLength(2)
    expect(rows[1]).toHaveTextContent('Amount')
    expect(rows[1]).toHaveTextContent('฿150,000')
    expect(rows[1]).toHaveTextContent('฿200,000')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Resync from library' }))
    await waitFor(() => expect(s.resyncExpense).toHaveBeenCalledWith(PLAN_ID, 'exp-1'))
  })

  it('resync dialog copes with a missing library entry', async () => {
    s.listExpenses.mockResolvedValue([{ ...PLAN_EXPENSE, outOfSync: true }])
    s.listTemplates.mockResolvedValue(page([]))
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Resync Tuition from library' }))
    expect(await screen.findByText(/library entry could not be loaded/i)).toBeInTheDocument()
  })

  it('adds an expense manually, toggles include and deletes', async () => {
    s.createExpense.mockResolvedValue(PLAN_EXPENSE)
    s.updateExpense.mockResolvedValue(PLAN_EXPENSE)
    s.deleteExpense.mockResolvedValue(undefined)
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: /Add expense/ }))
    const dialog = screen.getByRole('dialog', { name: 'Add expense' })
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Wedding')
    await userEvent.clear(within(dialog).getByLabelText('Amount (THB)'))
    await userEvent.type(within(dialog).getByLabelText('Amount (THB)'), '500000')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.createExpense).toHaveBeenCalled())
    expect(s.createExpense.mock.calls[0][1]).toMatchObject({ name: 'Wedding', kind: 'one_time', enabled: true })

    await userEvent.click(await screen.findByLabelText('Include Tuition in projections'))
    await waitFor(() => expect(s.updateExpense).toHaveBeenCalled())
    expect(s.updateExpense.mock.calls[0][2]).toMatchObject({ enabled: false })

    await userEvent.click(screen.getByRole('button', { name: 'Delete Tuition' }))
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(s.deleteExpense).toHaveBeenCalledWith(PLAN_ID, 'exp-1'))
  })

  it('edits an expense', async () => {
    s.updateExpense.mockResolvedValue(PLAN_EXPENSE)
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Tuition' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit expense' })
    expect(within(dialog).getByLabelText('End year')).toHaveValue('2034')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.updateExpense).toHaveBeenCalledWith(PLAN_ID, 'exp-1', expect.objectContaining({ kind: 'recurring' })))
  })

  it('empty and error states for expenses', async () => {
    s.listExpenses.mockResolvedValue([])
    const { unmount } = render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText(/No future expenses in this plan yet/)).toBeInTheDocument()
    unmount()
    s.listExpenses.mockRejectedValue(apiError(403, { detail: 'No expenses access' }))
    render(<IncomeExpensesTab planId={PLAN_ID} plan={PLAN} />)
    expect(await screen.findByText('No expenses access')).toBeInTheDocument()
  })
})
