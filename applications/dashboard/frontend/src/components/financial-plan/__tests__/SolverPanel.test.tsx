import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { SolverPanel, SolverResultView, formatSolverValue } from '../SolverPanel'
import { financialPlanService as svc, type SolveResult } from '@/services/financialPlan'
import { PLAN_ID, SCENARIO, SOLVED, SUMMARY, apiError } from './fixtures'

vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())

const s = vi.mocked(svc)

beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
})

describe('SolverResultView', () => {
  it('solved: shows the value in its unit, the baseline, confirmed summary and the disclaimer', () => {
    render(<SolverResultView result={SOLVED} />)
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent('Solved - Earliest retirement age: age 63')
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent('Current plan: age 60')
    expect(screen.getByText(/On track/)).toBeInTheDocument()
    expect(screen.getByTestId('fp-disclaimer')).toBeInTheDocument()
  })

  it('solved with a target reduction (max sustainable income)', () => {
    const r: SolveResult = {
      ...SOLVED, lever: 'max_sustainable_income', value: 28000, unit: 'thb_per_month', baselineValue: 35000, targetReduction: 7000,
    }
    render(<SolverResultView result={r} />)
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent('฿28,000 per month')
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent('reduced by ฿7,000 per month')
  })

  it('already_met: says no change is needed', () => {
    const r: SolveResult = { ...SOLVED, status: 'already_met', value: null, baselineValue: 60, confirmedSummary: null }
    render(<SolverResultView result={r} />)
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent(/already met/i)
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent('Current value: age 60')
    expect(screen.queryByText(/Solved/)).not.toBeInTheDocument()
  })

  it('unreachable: shows the reason and the closest attempt', () => {
    const r: SolveResult = {
      ...SOLVED, lever: 'required_return', status: 'unreachable', value: null, unit: 'rate', reason: 'cap_reached',
      confirmedSummary: null, closest: { value: 0.1, unmetNeedReal: 500000 },
    }
    render(<SolverResultView result={r} />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent(/Unreachable/)
    expect(alert).toHaveTextContent(/maximum value tried/i)
    expect(alert).toHaveTextContent('Closest found: 10% per year')
    expect(alert).toHaveTextContent('฿500,000')
  })

  it('unreachable with unknown reason, no closest, and warnings + saved scenario', () => {
    const r: SolveResult = {
      ...SOLVED, status: 'unreachable', value: null, reason: 'weird', confirmedSummary: null, closest: null,
      warnings: [{ code: 'NO_ASSETS' }], savedScenarioId: 'sc-9',
    }
    render(<SolverResultView result={r} />)
    expect(screen.getByRole('alert')).toHaveTextContent('weird')
    expect(screen.getByText(/no included assets/i)).toBeInTheDocument()
    expect(screen.getByText('Saved as a scenario.')).toBeInTheDocument()
  })

  it('renders SCENARIO_NOT_SAVED warning when savedScenarioId is null', () => {
    const r: SolveResult = { ...SOLVED, warnings: [{ code: 'SCENARIO_NOT_SAVED' }], savedScenarioId: null }
    render(<SolverResultView result={r} />)
    expect(screen.getByText(/could not be saved as a scenario/i)).toBeInTheDocument()
    expect(screen.queryByText(/SCENARIO_NOT_SAVED/)).not.toBeInTheDocument()
    expect(screen.queryByText('Saved as a scenario.')).not.toBeInTheDocument()
  })

  it('solved + cap_reached shows the reason', () => {
    render(<SolverResultView result={{ ...SOLVED, lever: 'max_sustainable_income', unit: 'thb_per_month', value: 90000, reason: 'cap_reached' }} />)
    expect(screen.getByTestId('solver-solved-reason')).toHaveTextContent(/search cap/i)
  })

  it('timeout shows the best-so-far value with a note, and none when no value', () => {
    const { unmount } = render(<SolverResultView result={{ ...SOLVED, status: 'unreachable', reason: 'timeout', value: 64, confirmedSummary: null }} />)
    expect(screen.getByTestId('solver-best-so-far')).toHaveTextContent('Timed out; best so far: age 64')
    unmount()
    render(<SolverResultView result={{ ...SOLVED, status: 'unreachable', reason: 'timeout', value: null, confirmedSummary: null }} />)
    expect(screen.queryByTestId('solver-best-so-far')).not.toBeInTheDocument()
  })

  it('labels additive levers as total lever values (solved and timeout)', () => {
    const base = { ...SOLVED, lever: 'extra_monthly_savings', unit: 'thb_per_month', value: 8000 }
    const { unmount } = render(<SolverResultView result={base} />)
    expect(screen.getByTestId('solver-outcome')).toHaveTextContent(/includes any amount already set in your base scenario/)
    unmount()
    render(<SolverResultView result={{ ...base, lever: 'income_increase', status: 'unreachable', reason: 'timeout', confirmedSummary: null }} />)
    expect(screen.getByTestId('solver-best-so-far')).toHaveTextContent(/includes any amount already set/)
  })

  it('503 on solve shows a friendly busy message', async () => {
    s.solve.mockRejectedValue(apiError(503, { detail: 'redis' }))
    render(<SolverPanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/busy - please try again shortly/i)
  })

  it('formatSolverValue handles every unit', () => {
    expect(formatSolverValue(null, 'age')).toBe('-')
    expect(formatSolverValue(61.2, 'age')).toBe('age 61')
    expect(formatSolverValue(5000, 'thb_per_month')).toBe('฿5,000 per month')
    expect(formatSolverValue(0.075, 'rate')).toBe('7.5% per year')
    expect(formatSolverValue(3, 'other')).toBe('3')
  })
})

describe('SolverPanel', () => {
  it('lists the five levers and runs only on click', async () => {
    s.solve.mockResolvedValue(SOLVED)
    render(<SolverPanel planId={PLAN_ID} scenarios={[SCENARIO]} />)
    expect(screen.getAllByRole('option').filter(o => /needed|age|income|return/i.test(o.textContent ?? '')).length).toBeGreaterThanOrEqual(5)
    expect(s.solve).not.toHaveBeenCalled()

    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    await waitFor(() => expect(s.solve).toHaveBeenCalledWith(PLAN_ID, { lever: 'retirement_age', baseScenarioId: null, saveAsScenario: null }))
    expect(await screen.findByLabelText('Solver result')).toBeInTheDocument()
  })

  it('sends the chosen lever, base scenario and save-as name', async () => {
    s.solve.mockResolvedValue({ ...SOLVED, savedScenarioId: 'sc-2' })
    render(<SolverPanel planId={PLAN_ID} scenarios={[SCENARIO]} />)
    await userEvent.selectOptions(screen.getByLabelText('Solve for'), 'extra_monthly_savings')
    await userEvent.selectOptions(screen.getByLabelText('Starting from'), 'sc-1')
    await userEvent.type(screen.getByLabelText(/Save answer as scenario/), '  Solved plan ')
    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    await waitFor(() => expect(s.solve).toHaveBeenCalledWith(PLAN_ID, {
      lever: 'extra_monthly_savings', baseScenarioId: 'sc-1', saveAsScenario: { name: 'Solved plan' },
    }))
    expect(await screen.findByText('Saved as a scenario.')).toBeInTheDocument()
  })

  it('rejects a blank save-as name client-side', async () => {
    render(<SolverPanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.type(screen.getByLabelText(/Save answer as scenario/), '   ')
    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    expect(screen.getByText('Name must not be blank')).toBeInTheDocument()
    expect(s.solve).not.toHaveBeenCalled()
  })

  it('DOB_REQUIRED shows the Personal Facts link', async () => {
    s.solve.mockRejectedValue(apiError(422, { detail: { code: 'DOB_REQUIRED', message: 'dob' } }))
    render(<SolverPanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    expect(await screen.findByRole('link', { name: 'Open Personal Facts' })).toHaveAttribute('href', '/financial-plan/profile')
  })

  it('429 shows the rate-limit message', async () => {
    s.solve.mockRejectedValue(apiError(429, { detail: 'Too many' }, { 'retry-after': '60' }))
    render(<SolverPanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/retry in 60 seconds/i)
  })

  it('never persists financial values in localStorage (only the UI mode preference)', async () => {
    s.solve.mockResolvedValue(SOLVED)
    render(<SolverPanel planId={PLAN_ID} scenarios={[]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run solver' }))
    await screen.findByLabelText('Solver result')
    const keys = Object.keys(window.localStorage)
    expect(keys.every(k => k === 'fp.valueMode')).toBe(true)
    expect(JSON.stringify(window.localStorage)).not.toContain(String(SUMMARY.netWorthNow))
  })
})
