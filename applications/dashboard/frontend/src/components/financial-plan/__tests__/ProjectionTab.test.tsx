import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { ProjectionTab } from '../ProjectionTab'
import { ProjectionTable, RealNominalToggle, SummaryTiles, WarningCallouts } from '../ProjectionViews'
import { financialPlanService as svc } from '@/services/financialPlan'
import { PLAN_ID, PROJECTION, SCENARIO, SUMMARY, apiError, makeYears } from './fixtures'

vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())

const s = vi.mocked(svc)

beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
  s.project.mockResolvedValue(PROJECTION)
  s.listScenarios.mockResolvedValue([SCENARIO])
})

describe('ProjectionTab', () => {
  it('runs the projection on open and renders tiles, chart, notices, table and disclaimer', async () => {
    render(<ProjectionTab planId={PLAN_ID} />)
    expect(screen.getByRole('status')).toHaveTextContent(/running projection/i)
    expect(await screen.findByText(/Shortfall: projected assets do not meet the target - assets run out at age 82/)).toBeInTheDocument()
    expect(s.project).toHaveBeenCalledWith(PLAN_ID, {}, undefined)
    expect(screen.getByTestId('projection-chart')).toBeInTheDocument()
    expect(screen.getByText(/no included assets/i)).toBeInTheDocument()
    expect(screen.getByTestId('fp-disclaimer')).toHaveTextContent(/not financial advice/i)
    expect(screen.getByText(/2 item\(s\) included, 1 excluded/)).toBeInTheDocument()
    expect(screen.getByRole('table')).toBeInTheDocument()
  })

  it('real/nominal toggle changes the tiles and persists only the mode preference', async () => {
    render(<ProjectionTab planId={PLAN_ID} />)
    await screen.findByText(/Shortfall:/)
    const required = () => screen.getByText('Required at retirement').nextElementSibling!.textContent
    expect(required()).toBe('฿9,000,000')
    await userEvent.click(screen.getByRole('button', { name: 'Nominal' }))
    expect(required()).toBe('฿12,000,000')
    expect(screen.getByRole('button', { name: 'Nominal' })).toHaveAttribute('aria-pressed', 'true')
    expect(window.localStorage.getItem('fp.valueMode')).toBe('nominal')
    expect(Object.keys(window.localStorage)).toEqual(['fp.valueMode'])
  })

  it('restores the saved mode preference', async () => {
    window.localStorage.setItem('fp.valueMode', 'nominal')
    render(<ProjectionTab planId={PLAN_ID} />)
    await screen.findByText(/Shortfall:/)
    expect(screen.getByRole('button', { name: 'Nominal' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('re-runs with the selected scenario', async () => {
    render(<ProjectionTab planId={PLAN_ID} />)
    await screen.findByText(/Shortfall:/)
    await waitFor(() => expect(screen.getByRole('option', { name: 'Save more' })).toBeInTheDocument())
    await userEvent.selectOptions(screen.getByLabelText('Scenario'), 'sc-1')
    await waitFor(() => expect(s.project).toHaveBeenLastCalledWith(PLAN_ID, { scenarioId: 'sc-1' }, undefined))
  })

  it('DOB_REQUIRED is shown as a banner linking to Personal Facts (no retry loop)', async () => {
    s.project.mockRejectedValue(apiError(422, { detail: { code: 'DOB_REQUIRED', message: 'Date of birth required' } }))
    render(<ProjectionTab planId={PLAN_ID} />)
    const link = await screen.findByRole('link', { name: 'Open Personal Facts' })
    expect(link).toHaveAttribute('href', '/financial-plan/profile')
    expect(s.project).toHaveBeenCalledTimes(1)
    expect(screen.queryByTestId('projection-chart')).not.toBeInTheDocument()
  })

  it.each([
    ['HORIZON_INVALID', 'Retirement must be before lifespan'],
    ['TOO_MANY_ITEMS', 'Too many items in plan'],
  ])('%s engine precondition message is surfaced', async (code, message) => {
    s.project.mockRejectedValue(apiError(422, { detail: { code, message } }))
    render(<ProjectionTab planId={PLAN_ID} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })

  it('429 shows the retry message', async () => {
    s.project.mockRejectedValue(apiError(429, { detail: 'x' }, { 'retry-after': '60' }))
    render(<ProjectionTab planId={PLAN_ID} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(/retry in 60 seconds/i)
  })
})

describe('ProjectionViews', () => {
  it('SummaryTiles shows surplus and on-track copy when the target is met', () => {
    render(<SummaryTiles summary={{ ...SUMMARY, meetsTarget: true, depletionAge: null, surplus: { nominal: 5, real: 4_000_000 }, fundedRatio: 1.25 }} mode="real" />)
    expect(screen.getByRole('status')).toHaveTextContent(/On track/)
    expect(screen.getByText('Surplus').nextElementSibling).toHaveTextContent('฿4,000,000')
    expect(screen.getByText('Funded ratio').nextElementSibling).toHaveTextContent('125%')
    expect(screen.getByText('Depletion age').nextElementSibling).toHaveTextContent('Not depleted')
  })

  it('SummaryTiles handles a null funded ratio and shortfall without depletion', () => {
    render(<SummaryTiles summary={{ ...SUMMARY, depletionAge: null, fundedRatio: null }} mode="nominal" />)
    expect(screen.getByRole('status')).toHaveTextContent(/Shortfall: projected assets do not meet the target\./)
    expect(screen.getByText('Funded ratio').nextElementSibling).toHaveTextContent('–')
    expect(screen.getByText('Shortfall').nextElementSibling).toHaveTextContent('฿4,000,000')
  })

  it('WarningCallouts are dismissible individually', async () => {
    render(<WarningCallouts warnings={[{ code: 'NO_ASSETS' }, { code: 'ALREADY_RETIRED' }]} />)
    expect(screen.getAllByRole('note')).toHaveLength(2)
    await userEvent.click(within(screen.getAllByRole('note')[0]).getByRole('button', { name: 'Dismiss notice' }))
    expect(screen.getAllByRole('note')).toHaveLength(1)
    expect(screen.getByText(/already at or past the retirement age/i)).toBeInTheDocument()
  })

  it('WarningCallouts renders nothing without warnings', () => {
    const { container } = render(<WarningCallouts warnings={[]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('ProjectionTable renders one row per year in the chosen mode, or an empty message', () => {
    const { rerender } = render(<ProjectionTable years={makeYears()} mode="real" />)
    expect(screen.getAllByRole('row')).toHaveLength(7)
    expect(screen.getByRole('columnheader', { name: 'Assets (real)' })).toBeInTheDocument()
    rerender(<ProjectionTable years={makeYears()} mode="nominal" />)
    expect(screen.getByRole('columnheader', { name: 'Assets (nominal)' })).toBeInTheDocument()
    rerender(<ProjectionTable years={[]} mode="real" />)
    expect(screen.getByText('No projection rows.')).toBeInTheDocument()
  })

  it('RealNominalToggle is a labelled pressed-state group', async () => {
    const onChange = vi.fn()
    render(<RealNominalToggle mode="real" onChange={onChange} />)
    expect(screen.getByRole('group', { name: 'Value basis' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Nominal' }))
    expect(onChange).toHaveBeenCalledWith('nominal')
  })
})
