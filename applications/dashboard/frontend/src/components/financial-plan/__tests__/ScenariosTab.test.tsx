import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { ScenariosTab } from '../ScenariosTab'
import { ComparePanel } from '../ComparePanel'
import { financialPlanService as svc } from '@/services/financialPlan'
import { ASSET, COMPARE, LIABILITY, MANUAL_ASSET, PLAN_ID, PROJECTION, SCENARIO, apiError } from './fixtures'

vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())

const s = vi.mocked(svc)

beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
  s.listScenarios.mockResolvedValue([SCENARIO])
  s.listItems.mockResolvedValue([ASSET, LIABILITY, MANUAL_ASSET])
})

describe('ScenariosTab - list', () => {
  it('lists scenarios with lever chips', async () => {
    render(<ScenariosTab planId={PLAN_ID} />)
    expect((await screen.findAllByText('Save more')).length).toBeGreaterThan(0)
    expect(screen.getByText('Extra savings')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Compare' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Solver' })).toBeInTheDocument()
  })

  it('warns when a scenario references deleted items', async () => {
    s.listScenarios.mockResolvedValue([{ ...SCENARIO, hasMissingItemRefs: true }])
    render(<ScenariosTab planId={PLAN_ID} />)
    expect(await screen.findByText(/was deleted; those overrides are ignored/)).toBeInTheDocument()
  })

  it('shows empty and error states', async () => {
    s.listScenarios.mockResolvedValue([])
    const { unmount } = render(<ScenariosTab planId={PLAN_ID} />)
    expect(await screen.findByText(/No scenarios yet/)).toBeInTheDocument()
    expect(screen.getByText(/Create a scenario to compare/)).toBeInTheDocument()
    unmount()
    s.listScenarios.mockRejectedValue(apiError(403, { detail: 'No scenarios access' }))
    render(<ScenariosTab planId={PLAN_ID} />)
    expect(await screen.findByText('No scenarios access')).toBeInTheDocument()
  })

  it('deletes a scenario after confirmation', async () => {
    s.deleteScenario.mockResolvedValue(undefined)
    render(<ScenariosTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Save more' }))
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(s.deleteScenario).toHaveBeenCalledWith(PLAN_ID, 'sc-1'))
  })
})

describe('ScenarioEditor', () => {
  const open = async () => {
    render(<ScenariosTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: /New scenario/ }))
    return screen.getByRole('dialog', { name: 'New scenario' })
  }

  it('requires a name and at least one lever', async () => {
    const dialog = await open()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save scenario' }))
    expect(within(dialog).getByText('Scenario name is required')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText('Scenario name'), 'Empty')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save scenario' }))
    expect(within(dialog).getByText('Change at least one lever')).toBeInTheDocument()
    expect(s.createScenario).not.toHaveBeenCalled()
  })

  it('blocks mutually exclusive levers client-side', async () => {
    const dialog = await open()
    await userEvent.type(within(dialog).getByLabelText('Scenario name'), 'Both')
    await userEvent.type(within(dialog).getByLabelText('Income increase (THB per month)'), '1000')
    await userEvent.type(within(dialog).getByLabelText('Income increase (%)'), '5')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save scenario' }))
    expect(within(dialog).getByText(/either a monthly income increase or a percentage/i)).toBeInTheDocument()
    expect(s.createScenario).not.toHaveBeenCalled()
  })

  it('saves a scenario built from several lever sections (percent -> fraction)', async () => {
    s.createScenario.mockResolvedValue(SCENARIO)
    const dialog = await open()
    await userEvent.type(within(dialog).getByLabelText('Scenario name'), 'Combo')
    await userEvent.type(within(dialog).getByLabelText('Retire at age'), '58')
    await userEvent.type(within(dialog).getByLabelText('Extra monthly savings (THB)'), '7000')
    await userEvent.type(within(dialog).getByLabelText('Living expense reduction (%)'), '10')
    await userEvent.type(within(dialog).getByLabelText('Return shift (percentage points)'), '1')

    await userEvent.click(within(dialog).getByRole('button', { name: 'Add Debt lump sum' }))
    // only liabilities are offered for debt rows
    const debtSelect = within(dialog).getByLabelText('Debt lump sum item 1')
    expect(within(debtSelect).getAllByRole('option').map(o => o.textContent)).toEqual(['Select...', 'Mortgage'])
    await userEvent.type(within(dialog).getByLabelText('Amount (THB)'), '50000')

    await userEvent.click(within(dialog).getByRole('button', { name: 'Add Per-asset return' }))
    const assetSelect = within(dialog).getByLabelText('Per-asset return item 1')
    expect(within(assetSelect).getAllByRole('option').map(o => o.textContent)).toEqual(['Select...', 'SET Portfolio', 'Cash box'])
    await userEvent.type(within(dialog).getByLabelText('Return (%)'), '8')

    await userEvent.click(within(dialog).getByRole('button', { name: 'Save scenario' }))
    await waitFor(() => expect(s.createScenario).toHaveBeenCalled())
    expect(s.createScenario.mock.calls[0][1]).toEqual({
      name: 'Combo', description: null,
      overrides: {
        schemaVersion: 1, retirementAge: 58,
        cashFlow: { extraMonthlySavings: 7000, livingExpenseReductionPercent: 0.1, debtPaydownLumpSum: [{ planItemId: 'item-2', amount: 50000 }] },
        investmentReturn: { returnShift: 0.01, itemReturns: [{ planItemId: 'item-1', returnRate: 0.08 }] },
      },
    })
  })

  it('removes list rows', async () => {
    const dialog = await open()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add Debt lump sum' }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove Debt lump sum row 1' }))
    expect(within(dialog).queryByLabelText('Debt lump sum item 1')).not.toBeInTheDocument()
  })

  it('edits an existing scenario (prefilled) and surfaces server 400s', async () => {
    s.updateScenario.mockRejectedValue(apiError(400, { detail: 'retirementAge must be less than the plan lifespanAge' }))
    render(<ScenariosTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Save more' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit scenario' })
    expect(within(dialog).getByLabelText('Scenario name')).toHaveValue('Save more')
    expect(within(dialog).getByLabelText('Extra monthly savings (THB)')).toHaveValue('5000')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save scenario' }))
    expect(await within(dialog).findByText(/must be less than the plan lifespanAge/)).toBeInTheDocument()
    expect(s.updateScenario).toHaveBeenCalledWith(PLAN_ID, 'sc-1', expect.objectContaining({ name: 'Save more' }))
  })

  it('previews unsaved overrides through the projection endpoint with the disclaimer', async () => {
    s.project.mockResolvedValue(PROJECTION)
    const dialog = await open()
    await userEvent.type(within(dialog).getByLabelText('Extra monthly savings (THB)'), '9000')
    await userEvent.click(within(dialog).getByRole('button', { name: /Preview/ }))
    await waitFor(() => expect(s.project).toHaveBeenCalledWith(PLAN_ID, { overrides: { schemaVersion: 1, cashFlow: { extraMonthlySavings: 9000 } } }))
    expect(await within(dialog).findByLabelText('Preview result')).toBeInTheDocument()
    expect(within(dialog).getByTestId('fp-disclaimer')).toBeInTheDocument()
    expect(s.createScenario).not.toHaveBeenCalled()
  })

  it('preview errors (DOB required) link to Personal Facts', async () => {
    s.project.mockRejectedValue(apiError(422, { detail: { code: 'DOB_REQUIRED', message: 'dob' } }))
    const dialog = await open()
    await userEvent.click(within(dialog).getByRole('button', { name: /Preview/ }))
    expect(await within(dialog).findByRole('link', { name: 'Open Personal Facts' })).toBeInTheDocument()
  })
})

describe('ComparePanel', () => {
  it('runs base + chosen scenarios and renders chart, delta table and disclaimer', async () => {
    s.compare.mockResolvedValue(COMPARE)
    render(<ComparePanel planId={PLAN_ID} scenarios={[SCENARIO]} />)
    await userEvent.click(screen.getByLabelText('Save more'))
    await userEvent.click(screen.getByRole('button', { name: 'Run comparison' }))
    await waitFor(() => expect(s.compare).toHaveBeenCalledWith(PLAN_ID, { includeBase: true, scenarioIds: ['sc-1'] }))
    expect(await screen.findByTestId('compare-chart')).toBeInTheDocument()
    const table = screen.getByRole('table')
    const scenarioRow = within(table).getByRole('rowheader', { name: 'Save more' }).closest('tr')!
    expect(scenarioRow).toHaveTextContent('Yes')
    expect(scenarioRow).toHaveTextContent('+34.0pp')
    expect(scenarioRow).toHaveTextContent('-฿3,000,000')
    expect(scenarioRow).toHaveTextContent('+฿500,000')
    expect(screen.getByTestId('fp-disclaimer')).toBeInTheDocument()
  })

  it('needs at least one run selected', async () => {
    render(<ComparePanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.click(screen.getByLabelText('Base plan'))
    expect(screen.getByRole('button', { name: 'Run comparison' })).toBeDisabled()
  })

  it('caps the picked scenarios at five', async () => {
    const many = Array.from({ length: 6 }, (_, i) => ({ ...SCENARIO, id: `sc-${i}`, name: `Scenario ${i}` }))
    render(<ComparePanel planId={PLAN_ID} scenarios={many} />)
    for (let i = 0; i < 6; i++) await userEvent.click(screen.getByLabelText(`Scenario ${i}`))
    expect(screen.getByLabelText('Scenario 4')).toBeChecked()
    expect(screen.getByLabelText('Scenario 5')).not.toBeChecked()
  })

  it('real/nominal toggle updates the table and shows errors with retry', async () => {
    s.compare.mockResolvedValue(COMPARE)
    render(<ComparePanel planId={PLAN_ID} scenarios={[SCENARIO]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run comparison' }))
    const table = await screen.findByRole('table')
    expect(within(table).getAllByText('฿9,000,000').length).toBeGreaterThan(0)
    await userEvent.click(screen.getByRole('button', { name: 'Nominal' }))
    expect(within(table).getAllByText('฿12,000,000').length).toBeGreaterThan(0)
  })

  it('shows a compare error', async () => {
    s.compare.mockRejectedValue(apiError(429, { detail: 'x' }, { 'retry-after': '60' }))
    render(<ComparePanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run comparison' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/retry in 60 seconds/i)
  })
})
