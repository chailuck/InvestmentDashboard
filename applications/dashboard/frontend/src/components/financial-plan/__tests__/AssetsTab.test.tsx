import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { render } from '@/test/test-utils'
import { AssetsTab, valueSourceLabel } from '../AssetsTab'
import { financialPlanService as svc } from '@/services/financialPlan'
import { trackingService } from '@/services/tracking'
import { ASSET, LIABILITY, MANUAL_ASSET, PLAN_ID, RULES, apiError } from './fixtures'

vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/services/financialPlan', async () => (await import('./svcMock')).buildServiceMock())
vi.mock('@/services/tracking', () => ({ trackingService: { listSets: vi.fn() } }))

const s = vi.mocked(svc)
const tracking = vi.mocked(trackingService)

beforeEach(() => {
  vi.clearAllMocks()
  s.listItems.mockResolvedValue([ASSET, LIABILITY, MANUAL_ASSET])
  s.getTypeRules.mockResolvedValue(RULES)
  tracking.listSets.mockResolvedValue([
    { id: 'set-1', name: 'Main Set', description: null, createdAt: '', updatedAt: '' },
    { id: 'set-2', name: 'Retirement', description: null, createdAt: '', updatedAt: '' },
  ])
})

describe('AssetsTab - table', () => {
  it('renders items with value-source badges, excluded chips and included totals', async () => {
    render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText('SET Portfolio')).toBeInTheDocument()
    expect(screen.getByText('Live 2026-Q3')).toBeInTheDocument()
    expect(screen.getAllByText('Manual').length).toBeGreaterThan(0)
    // Mortgage is excluded -> chip + not counted in totals
    const mortgageRow = screen.getByText('Mortgage').closest('tr')!
    expect(within(mortgageRow).getByText('excluded')).toBeInTheDocument()
    expect(within(mortgageRow).getByLabelText('Include Mortgage in projections')).not.toBeChecked()
    expect(screen.getByText(/Assets ฿1,250,000 - Liabilities ฿0 - Net/)).toBeInTheDocument()
  })

  it('flags broken links', async () => {
    s.listItems.mockResolvedValue([{ ...ASSET, linkBroken: true }])
    render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText('Link broken')).toBeInTheDocument()
  })

  it('shows the empty and error states', async () => {
    s.listItems.mockResolvedValue([])
    const { unmount } = render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText(/No assets or liabilities yet/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Refresh values/ })).toBeDisabled()
    unmount()
    s.listItems.mockRejectedValue(apiError(403, { detail: 'Forbidden' }))
    render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText('Forbidden')).toBeInTheDocument()
  })

  it('valueSourceLabel covers every source', () => {
    expect(valueSourceLabel({ valueSource: 'live', asOf: null, frozenAsOf: null })).toBe('Live')
    expect(valueSourceLabel({ valueSource: 'frozen', asOf: null, frozenAsOf: '2026-Q2' })).toBe('Frozen 2026-Q2')
    expect(valueSourceLabel({ valueSource: 'cache', asOf: null, frozenAsOf: null })).toBe('Cache')
    expect(valueSourceLabel({ valueSource: 'manual', asOf: null, frozenAsOf: null })).toBe('Manual')
  })
})

describe('AssetsTab - actions', () => {
  it('freezes a live-linked item, and unfreezes a frozen one', async () => {
    s.freezeItem.mockResolvedValue({ ...ASSET, isFrozen: true, valueSource: 'frozen' })
    s.unfreezeItem.mockResolvedValue(ASSET)
    const { unmount } = render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Freeze SET Portfolio' }))
    await waitFor(() => expect(s.freezeItem).toHaveBeenCalledWith(PLAN_ID, 'item-1'))
    // manual items have no freeze control
    expect(screen.queryByRole('button', { name: 'Freeze Cash box' })).not.toBeInTheDocument()
    unmount()

    s.listItems.mockResolvedValue([{ ...ASSET, isFrozen: true, valueSource: 'frozen', frozenAsOf: '2026-Q2' }])
    render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText('Frozen 2026-Q2')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Unfreeze SET Portfolio' }))
    await waitFor(() => expect(s.unfreezeItem).toHaveBeenCalledWith(PLAN_ID, 'item-1'))
  })

  it('refreshes live values', async () => {
    s.refreshItems.mockResolvedValue({ updated: 2 })
    render(<AssetsTab planId={PLAN_ID} />)
    await screen.findByText('SET Portfolio')
    await userEvent.click(screen.getByRole('button', { name: /Refresh values/ }))
    await waitFor(() => expect(s.refreshItems).toHaveBeenCalledWith(PLAN_ID))
  })

  it('shows action errors (e.g. freeze failure)', async () => {
    s.freezeItem.mockRejectedValue(apiError(409, { detail: 'No balance to freeze' }))
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Freeze SET Portfolio' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('No balance to freeze')
  })

  it('quick include toggle sends an include override', async () => {
    s.updateItem.mockResolvedValue({ ...LIABILITY, included: true })
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByLabelText('Include Mortgage in projections'))
    await waitFor(() => expect(s.updateItem).toHaveBeenCalled())
    const [, itemId, input] = s.updateItem.mock.calls[0]
    expect(itemId).toBe('item-2')
    expect(input).toMatchObject({ kind: 'liability', includeOverride: true, interestRate: 0.04 })
  })

  it('toggling an included item sends exclude', async () => {
    s.updateItem.mockResolvedValue(ASSET)
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByLabelText('Include SET Portfolio in projections'))
    await waitFor(() => expect(s.updateItem.mock.calls[0][2]).toMatchObject({ includeOverride: false }))
  })

  it('adds a liability via the form with validation', async () => {
    s.createItem.mockResolvedValue(LIABILITY)
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: /Add item/ }))
    const dialog = screen.getByRole('dialog', { name: 'Add item' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(within(dialog).getByText('Name is required')).toBeInTheDocument()

    await userEvent.selectOptions(within(dialog).getByLabelText('Kind'), 'liability')
    expect(within(dialog).queryByLabelText('Return (% per year)')).not.toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Car loan')
    await userEvent.clear(within(dialog).getByLabelText('Amount (THB)'))
    await userEvent.type(within(dialog).getByLabelText('Amount (THB)'), '400000')
    await userEvent.type(within(dialog).getByLabelText('Interest rate (% per year)'), '5')
    await userEvent.type(within(dialog).getByLabelText('Remaining term (months)'), '0')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(within(dialog).getByText(/between 1 and 1200/)).toBeInTheDocument()
    await userEvent.clear(within(dialog).getByLabelText('Remaining term (months)'))
    await userEvent.type(within(dialog).getByLabelText('Remaining term (months)'), '48')
    await userEvent.selectOptions(within(dialog).getByLabelText('Item type'), 'type-2')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.createItem).toHaveBeenCalled())
    expect(s.createItem.mock.calls[0][1]).toMatchObject({
      kind: 'liability', name: 'Car loan', amount: 400000, interestRate: 0.05, remainingTermMonths: 48, itemTypeId: 'type-2',
    })
  })

  it('edits an item with the kind locked', async () => {
    s.updateItem.mockResolvedValue(MANUAL_ASSET)
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Cash box' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit item' })
    expect(within(dialog).getByLabelText('Kind')).toBeDisabled()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(s.updateItem).toHaveBeenCalledWith(PLAN_ID, 'item-3', expect.objectContaining({ name: 'Cash box' })))
  })

  it('deletes an item after confirmation', async () => {
    s.deleteItem.mockResolvedValue(undefined)
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Cash box' }))
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(s.deleteItem).toHaveBeenCalledWith(PLAN_ID, 'item-3'))
  })
})

describe('AssetsTab - import dialog', () => {
  it('imports a tracking set in live mode by default and reports created/skipped', async () => {
    s.importTrackingSet.mockResolvedValue({ created: 3, skipped: 1, items: [] })
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: /Import from tracking set/ }))
    const dialog = screen.getByRole('dialog', { name: 'Import from tracking set' })
    await waitFor(() => expect(within(dialog).getByLabelText('Tracking set')).toHaveValue('set-1'))
    expect(within(dialog).getByRole('radio', { name: /Live/ })).toBeChecked()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Import' }))
    await waitFor(() => expect(s.importTrackingSet).toHaveBeenCalledWith(PLAN_ID, { trackingSetId: 'set-1', mode: 'live', skipExisting: true }))
    expect(await within(dialog).findByText('Imported 3 item(s); skipped 1 already in the plan.')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Done' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('supports frozen mode, another set and not skipping existing', async () => {
    s.importTrackingSet.mockResolvedValue({ created: 1, skipped: 0, items: [] })
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: /Import from tracking set/ }))
    const dialog = screen.getByRole('dialog')
    await waitFor(() => expect(within(dialog).getByLabelText('Tracking set')).toHaveValue('set-1'))
    await userEvent.selectOptions(within(dialog).getByLabelText('Tracking set'), 'set-2')
    await userEvent.click(within(dialog).getByRole('radio', { name: /Frozen/ }))
    await userEvent.click(within(dialog).getByLabelText('Skip items already in this plan'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Import' }))
    await waitFor(() => expect(s.importTrackingSet).toHaveBeenCalledWith(PLAN_ID, { trackingSetId: 'set-2', mode: 'frozen', skipExisting: false }))
  })

  it('shows an import error and the no-sets message', async () => {
    s.importTrackingSet.mockRejectedValue(apiError(404, { detail: 'Tracking set not found' }))
    const { unmount } = render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: /Import from tracking set/ }))
    const dialog = screen.getByRole('dialog')
    await waitFor(() => expect(within(dialog).getByLabelText('Tracking set')).toHaveValue('set-1'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Import' }))
    expect(await within(dialog).findByText('Tracking set not found')).toBeInTheDocument()
    unmount()

    tracking.listSets.mockResolvedValue([])
    render(<AssetsTab planId={PLAN_ID} />)
    await userEvent.click(await screen.findByRole('button', { name: /Import from tracking set/ }))
    expect(await screen.findByText(/No tracking sets yet/)).toBeInTheDocument()
  })
})

describe('AssetsTab - type rules', () => {
  it('shows rules, saves only when changed', async () => {
    s.putTypeRules.mockResolvedValue(RULES)
    render(<AssetsTab planId={PLAN_ID} />)
    const stocks = await screen.findByLabelText('Stocks')
    expect(stocks).toBeChecked()
    expect(screen.getByLabelText('House (property)')).not.toBeChecked()
    const save = screen.getByRole('button', { name: 'Save rules' })
    expect(save).toBeDisabled()
    await userEvent.click(screen.getByLabelText('House (property)'))
    expect(save).toBeEnabled()
    await userEvent.click(save)
    await waitFor(() => expect(s.putTypeRules).toHaveBeenCalledWith(PLAN_ID, [
      { itemTypeId: 'type-1', included: true }, { itemTypeId: 'type-2', included: true },
    ]))
  })

  it('shows errors and empty rule lists', async () => {
    s.getTypeRules.mockResolvedValue([])
    const { unmount } = render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText('No item types available.')).toBeInTheDocument()
    unmount()
    s.getTypeRules.mockRejectedValue(apiError(403, { detail: 'Rules forbidden' }))
    render(<AssetsTab planId={PLAN_ID} />)
    expect(await screen.findByText('Rules forbidden')).toBeInTheDocument()
  })
})
