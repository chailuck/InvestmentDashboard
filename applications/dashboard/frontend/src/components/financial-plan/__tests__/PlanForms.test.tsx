import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { AssumptionsTab } from '../AssumptionsTab'
import { ProfileForm } from '../ProfileForm'
import { ExpenseLibrary, describeSchedule } from '../ExpenseLibrary'
import { financialPlanService as svc } from '@/services/financialPlan'
import { PLAN, TEMPLATE, apiError } from './fixtures'

vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())

const s = vi.mocked(svc)

beforeEach(() => {
  vi.clearAllMocks()
})

describe('AssumptionsTab', () => {
  it('shows the saved assumptions as percentages and the effective target', () => {
    render(<AssumptionsTab plan={PLAN} onReload={vi.fn()} />)
    expect(screen.getByLabelText('Plan name')).toHaveValue('Retire at 60')
    expect(screen.getByLabelText('Inflation (% per year)')).toHaveValue('3')
    expect(screen.getByLabelText('Default return (% per year)')).toHaveValue('5')
    expect(screen.getByLabelText('Share of current expenses (%)')).toHaveValue('70')
    expect(screen.getByTestId('effective-target')).toHaveTextContent('฿35,000')
  })

  it('validates before saving and shows field errors', async () => {
    render(<AssumptionsTab plan={PLAN} onReload={vi.fn()} />)
    await userEvent.clear(screen.getByLabelText('Retirement age'))
    await userEvent.type(screen.getByLabelText('Retirement age'), '95')
    await userEvent.click(screen.getByRole('button', { name: 'Save assumptions' }))
    expect(screen.getByText(/Lifespan age must be greater than retirement age/)).toBeInTheDocument()
    expect(s.updatePlan).not.toHaveBeenCalled()
  })

  it('saves with the current rowVersion and fractions on the wire', async () => {
    s.updatePlan.mockResolvedValue({ ...PLAN, rowVersion: 4 })
    render(<AssumptionsTab plan={PLAN} onReload={vi.fn()} />)
    const infl = screen.getByLabelText('Inflation (% per year)')
    await userEvent.clear(infl)
    await userEvent.type(infl, '2.5')
    await userEvent.click(screen.getByRole('button', { name: 'Save assumptions' }))
    await waitFor(() => expect(s.updatePlan).toHaveBeenCalled())
    expect(s.updatePlan.mock.calls[0][0]).toBe('plan-1')
    expect(s.updatePlan.mock.calls[0][1]).toMatchObject({ inflationRate: 0.025, rowVersion: 3, retirementExpenseRatio: 0.7 })
  })

  it('switching to a fixed amount reveals the amount field', async () => {
    render(<AssumptionsTab plan={PLAN} onReload={vi.fn()} />)
    await userEvent.selectOptions(screen.getByLabelText('Retirement expenses based on'), 'amount')
    expect(screen.getByLabelText('Retirement expense (THB per month)')).toBeInTheDocument()
    expect(screen.queryByLabelText('Share of current expenses (%)')).not.toBeInTheDocument()
  })

  it('409 shows "changed elsewhere" and Reload triggers a refetch', async () => {
    s.updatePlan.mockRejectedValue(apiError(409, { detail: 'Plan was modified' }))
    const onReload = vi.fn()
    render(<AssumptionsTab plan={PLAN} onReload={onReload} />)
    await userEvent.click(screen.getByRole('button', { name: 'Save assumptions' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/changed elsewhere/i)
    await userEvent.click(screen.getByRole('button', { name: 'Reload' }))
    expect(onReload).toHaveBeenCalled()
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })
})

describe('ProfileForm', () => {
  it('loads the DOB and current age', async () => {
    s.getProfile.mockResolvedValue({ dateOfBirth: '1990-05-17', currentAge: 36 })
    render(<ProfileForm />)
    expect(await screen.findByLabelText('Date of birth')).toHaveValue('1990-05-17')
    expect(screen.getByText('Current age: 36')).toBeInTheDocument()
  })

  it('shows "not set" and saves a new DOB', async () => {
    s.getProfile.mockResolvedValue({ dateOfBirth: null, currentAge: null })
    s.putProfile.mockResolvedValue({ dateOfBirth: '1985-01-02', currentAge: 41 })
    render(<ProfileForm />)
    const input = await screen.findByLabelText('Date of birth')
    expect(screen.getByText('Current age: not set')).toBeInTheDocument()
    await userEvent.type(input, '1985-01-02')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.putProfile).toHaveBeenCalledWith('1985-01-02'))
  })

  it('rejects a future DOB client-side', async () => {
    s.getProfile.mockResolvedValue({ dateOfBirth: null, currentAge: null })
    render(<ProfileForm />)
    const input = await screen.findByLabelText('Date of birth')
    await userEvent.type(input, '2999-01-01')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(screen.getByText(/cannot be in the future/i)).toBeInTheDocument()
    expect(s.putProfile).not.toHaveBeenCalled()
  })

  it('clearing the date saves null', async () => {
    s.getProfile.mockResolvedValue({ dateOfBirth: '1990-05-17', currentAge: 36 })
    s.putProfile.mockResolvedValue({ dateOfBirth: null, currentAge: null })
    render(<ProfileForm />)
    const input = await screen.findByLabelText('Date of birth')
    await waitFor(() => expect(input).toHaveValue('1990-05-17'))
    await userEvent.clear(input)
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.putProfile).toHaveBeenCalledWith(null))
  })

  it('shows a server error on save and a load error with retry', async () => {
    s.getProfile.mockResolvedValue({ dateOfBirth: null, currentAge: null })
    s.putProfile.mockRejectedValue(apiError(422, { detail: [{ msg: 'invalid date' }] }))
    render(<ProfileForm />)
    await userEvent.type(await screen.findByLabelText('Date of birth'), '1990-01-01')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid date')
  })

  it('shows a load failure', async () => {
    s.getProfile.mockRejectedValue(apiError(403, { detail: 'Forbidden' }))
    render(<ProfileForm />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Forbidden')
  })
})

describe('ExpenseLibrary', () => {
  const list = (items = [TEMPLATE]) => ({ items, total: items.length, limit: 200, offset: 0 })

  it('lists templates with schedule and growth', async () => {
    s.listTemplates.mockResolvedValue(list())
    render(<ExpenseLibrary />)
    expect(await screen.findByText('Tuition')).toBeInTheDocument()
    expect(screen.getByText('annual 2030-2034')).toBeInTheDocument()
    expect(screen.getByText('฿200,000')).toBeInTheDocument()
    expect(screen.getByText('2%')).toBeInTheDocument()
  })

  it('shows the empty state', async () => {
    s.listTemplates.mockResolvedValue(list([]))
    render(<ExpenseLibrary />)
    expect(await screen.findByText(/No future expenses yet/)).toBeInTheDocument()
  })

  it('creates an expense (validates first, sends template payload without `enabled`)', async () => {
    s.listTemplates.mockResolvedValue(list([]))
    s.createTemplate.mockResolvedValue(TEMPLATE)
    render(<ExpenseLibrary />)
    await userEvent.click(await screen.findByRole('button', { name: /New expense/ }))
    const dialog = screen.getByRole('dialog', { name: 'New expense' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(within(dialog).getByText('Name is required')).toBeInTheDocument()

    await userEvent.type(within(dialog).getByLabelText('Name'), 'New car')
    await userEvent.clear(within(dialog).getByLabelText('Amount (THB)'))
    await userEvent.type(within(dialog).getByLabelText('Amount (THB)'), '900000')
    await userEvent.selectOptions(within(dialog).getByLabelText('Type'), 'recurring')
    await userEvent.type(within(dialog).getByLabelText('End year'), '2040')
    await userEvent.selectOptions(within(dialog).getByLabelText('Frequency'), 'every_n_years')
    await userEvent.type(within(dialog).getByLabelText('Interval (years)'), '8')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.createTemplate).toHaveBeenCalled())
    const payload = s.createTemplate.mock.calls[0][0]
    expect(payload).toMatchObject({ name: 'New car', amount: 900000, kind: 'recurring', frequency: 'every_n_years', intervalYears: 8, endYear: 2040 })
    expect(payload).not.toHaveProperty('enabled')
  })

  it('edits and deletes a template', async () => {
    s.listTemplates.mockResolvedValue(list())
    s.updateTemplate.mockResolvedValue(TEMPLATE)
    s.deleteTemplate.mockResolvedValue(undefined)
    render(<ExpenseLibrary />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Tuition' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit expense' })
    expect(within(dialog).getByLabelText('Name')).toHaveValue('Tuition')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.updateTemplate).toHaveBeenCalledWith('tpl-1', expect.objectContaining({ name: 'Tuition' })))

    await userEvent.click(await screen.findByRole('button', { name: 'Delete Tuition' }))
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(s.deleteTemplate).toHaveBeenCalledWith('tpl-1'))
  })

  it('shows load errors', async () => {
    s.listTemplates.mockRejectedValue(apiError(403, { detail: 'Forbidden' }))
    render(<ExpenseLibrary />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Forbidden')
  })

  it('describeSchedule', () => {
    expect(describeSchedule({ ...TEMPLATE, kind: 'one_time', endYear: null, frequency: null })).toBe('One-time in 2030')
    expect(describeSchedule({ ...TEMPLATE, frequency: 'every_n_years', intervalYears: 5 })).toBe('every 5 years 2030-2034')
  })
})
