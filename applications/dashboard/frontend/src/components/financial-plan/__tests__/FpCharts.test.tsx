import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { CompareChart, EmptyChart, ProjectionChart } from '../FpCharts'
import { COMPARE, makeYears } from './fixtures'

describe('ProjectionChart', () => {
  const props = { years: makeYears(), mode: 'real' as const, retirementAge: 60, depletionAge: 80, requiredCapital: 2_000_000 }

  it('renders both series, markers and the required-capital line with an accessible summary', () => {
    render(<ProjectionChart {...props} />)
    const svg = screen.getByRole('img')
    expect(svg).toHaveAttribute('aria-label', expect.stringContaining('Retirement at 60'))
    expect(svg.getAttribute('aria-label')).toMatch(/depleted at age 80/)
    expect(svg.getAttribute('aria-label')).toMatch(/real terms/)
    expect(screen.getByTestId('assets-line').getAttribute('d')).toMatch(/^M/)
    expect(screen.getByTestId('networth-line')).toBeInTheDocument()
    expect(screen.getByTestId('retirement-marker')).toBeInTheDocument()
    expect(screen.getByTestId('depletion-marker')).toBeInTheDocument()
    expect(screen.getByTestId('required-capital-line')).toBeInTheDocument()
  })

  it('omits depletion marker and required line when not applicable', () => {
    render(<ProjectionChart {...props} depletionAge={null} requiredCapital={null} />)
    expect(screen.queryByTestId('depletion-marker')).not.toBeInTheDocument()
    expect(screen.queryByTestId('required-capital-line')).not.toBeInTheDocument()
    expect(screen.getByRole('img').getAttribute('aria-label')).toMatch(/last through the planning horizon/)
  })

  it('omits markers outside the age domain', () => {
    render(<ProjectionChart {...props} retirementAge={30} depletionAge={120} />)
    expect(screen.queryByTestId('retirement-marker')).not.toBeInTheDocument()
    expect(screen.queryByTestId('depletion-marker')).not.toBeInTheDocument()
  })

  it('real and nominal modes draw different lines', () => {
    const { unmount } = render(<ProjectionChart {...props} mode="real" />)
    const real = screen.getByTestId('assets-line').getAttribute('d')
    unmount()
    render(<ProjectionChart {...props} mode="nominal" />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toMatch(/nominal terms/)
    expect(screen.getByTestId('assets-line').getAttribute('d')).not.toBe(real)
  })

  it('arrow keys move a cursor and announce the readout; Escape clears it', async () => {
    render(<ProjectionChart {...props} />)
    const svg = screen.getByRole('img')
    svg.focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('Age 50: assets ฿600,000')
    await userEvent.keyboard('{ArrowRight}')
    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('Age 55')
    await userEvent.keyboard('{ArrowLeft}')
    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('Age 50')
    await userEvent.keyboard('{Escape}')
    expect(document.querySelector('[aria-live="polite"]')).toBeEmptyDOMElement()
  })

  it('shows a tooltip on hover and hides it on leave', () => {
    render(<ProjectionChart {...props} />)
    const svg = screen.getByRole('img')
    fireEvent.mouseMove(svg, { clientX: 300, clientY: 100 })
    expect(screen.getByText(/^Age \d+ \(\d{4}\)$/)).toBeInTheDocument()
    fireEvent.mouseLeave(svg)
    expect(screen.queryByText(/^Age \d+ \(\d{4}\)$/)).not.toBeInTheDocument()
  })

  it('renders the empty state when there are no years', () => {
    render(<ProjectionChart {...props} years={[]} />)
    expect(screen.getByRole('status')).toHaveTextContent(/no projection data/i)
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('handles a single-year series', () => {
    render(<ProjectionChart {...props} years={makeYears().slice(0, 1)} depletionAge={null} />)
    expect(screen.getByTestId('assets-line')).toBeInTheDocument()
  })
})

describe('CompareChart', () => {
  it('draws one line per run with legend toggles', async () => {
    render(<CompareChart runs={COMPARE.runs} mode="real" />)
    expect(screen.getByTestId('compare-line-0')).toBeInTheDocument()
    expect(screen.getByTestId('compare-line-1')).toBeInTheDocument()
    expect(screen.getByRole('img').getAttribute('aria-label')).toMatch(/Base plan: .*Save more: /)

    const legendBtn = screen.getByRole('button', { name: 'Save more' })
    expect(legendBtn).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(legendBtn)
    expect(legendBtn).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByTestId('compare-line-1')).toHaveAttribute('opacity', '0')
    await userEvent.click(legendBtn)
    expect(screen.getByTestId('compare-line-1')).toHaveAttribute('opacity', '1')
  })

  it('switches between real and nominal values', () => {
    const { unmount } = render(<CompareChart runs={COMPARE.runs} mode="real" />)
    const real = screen.getByTestId('compare-line-0').getAttribute('d')
    unmount()
    render(<CompareChart runs={COMPARE.runs} mode="nominal" />)
    expect(screen.getByTestId('compare-line-0').getAttribute('d')).not.toBe(real)
  })

  it('shows an empty state with no runs or no year data', () => {
    const { unmount } = render(<CompareChart runs={[]} mode="real" />)
    expect(screen.getByRole('status')).toHaveTextContent(/no runs/i)
    unmount()
    render(<CompareChart runs={[{ ...COMPARE.runs[0], years: [] }]} mode="real" />)
    expect(screen.getByRole('status')).toBeInTheDocument()
  })

  it('EmptyChart accepts a custom label', () => {
    render(<EmptyChart label="Nothing yet" />)
    expect(screen.getByText('Nothing yet')).toBeInTheDocument()
  })
})
