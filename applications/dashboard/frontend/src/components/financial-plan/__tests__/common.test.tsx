import { describe, it, expect, vi } from 'vitest'
import { screen, render, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  CheckboxField, ConfirmDialog, DISCLAIMER_TEXT, DisclaimerBanner, EmptyBlock, FormActions, FpErrorBanner, LoadingBlock,
  Modal, NumberField, SelectField, TextField,
} from '../common'
import { apiError } from './fixtures'

describe('DisclaimerBanner', () => {
  it('shows the not-financial-advice text', () => {
    render(<DisclaimerBanner />)
    expect(screen.getByTestId('fp-disclaimer')).toHaveTextContent(DISCLAIMER_TEXT)
    expect(DISCLAIMER_TEXT).toMatch(/not financial advice/i)
  })
})

describe('FpErrorBanner', () => {
  it('renders nothing without an error', () => {
    const { container } = render(<FpErrorBanner error={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('maps DOB_REQUIRED to a link to Personal Facts (no retry button)', () => {
    render(<FpErrorBanner error={apiError(422, { detail: { code: 'DOB_REQUIRED', message: 'dob' } })} onRetry={vi.fn()} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/date of birth is needed/i)
    expect(screen.getByRole('link', { name: 'Open Personal Facts' })).toHaveAttribute('href', '/financial-plan/profile')
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('maps DOB_IN_FUTURE to the same link with a different message', () => {
    render(<FpErrorBanner error={apiError(422, { detail: { code: 'DOB_IN_FUTURE', message: 'x' } })} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/in the future/i)
    expect(screen.getByRole('link', { name: 'Open Personal Facts' })).toBeInTheDocument()
  })

  it('maps DOB_INVALID to the Personal Facts link with an invalid-date message', () => {
    render(<FpErrorBanner error={apiError(422, { detail: { code: 'DOB_INVALID', message: 'x' } })} onRetry={vi.fn()} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/not valid/i)
    expect(screen.getByRole('link', { name: 'Open Personal Facts' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('shows a friendly message for HORIZON_INVALID when the server sends none', () => {
    render(<FpErrorBanner error={apiError(422, { detail: { code: 'HORIZON_INVALID' } })} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/retirement age must be before/i)
  })

  it('409 offers Reload', async () => {
    const onReload = vi.fn()
    render(<FpErrorBanner error={apiError(409, { detail: 'row version mismatch' })} onReload={onReload} onRetry={vi.fn()} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/changed elsewhere/i)
    await userEvent.click(screen.getByRole('button', { name: 'Reload' }))
    expect(onReload).toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('429 shows the retry-after message', () => {
    render(<FpErrorBanner error={apiError(429, { detail: 'x' }, { 'retry-after': '60' })} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/retry in 60 seconds/i)
  })

  it('generic errors show the message and a Retry action', async () => {
    const onRetry = vi.fn()
    render(<FpErrorBanner error={apiError(500, { detail: 'boom' })} onRetry={onRetry} />)
    expect(screen.getByRole('alert')).toHaveTextContent('boom')
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(onRetry).toHaveBeenCalled()
  })
})

describe('Modal / ConfirmDialog', () => {
  it('is an accessible dialog that closes on Escape and the close button', async () => {
    const onClose = vi.fn()
    render(<Modal title="Hello" onClose={onClose}><input aria-label="first" /></Modal>)
    const dialog = screen.getByRole('dialog', { name: 'Hello' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(screen.getByLabelText('first')).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'Close dialog' }))
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('type-name confirmation keeps Delete disabled until the name matches', async () => {
    const onConfirm = vi.fn()
    render(<ConfirmDialog title="Delete plan" message="gone" requireText="My plan" onConfirm={onConfirm} onClose={vi.fn()} />)
    const del = screen.getByRole('button', { name: 'Delete' })
    expect(del).toBeDisabled()
    await userEvent.type(screen.getByLabelText(/to confirm/i), 'My pla')
    expect(del).toBeDisabled()
    await userEvent.type(screen.getByLabelText(/to confirm/i), 'n')
    expect(del).toBeEnabled()
    await userEvent.click(del)
    expect(onConfirm).toHaveBeenCalled()
  })

  it('shows an error from the failed action', () => {
    render(<ConfirmDialog title="Delete" message="m" error={apiError(404, { detail: 'Plan not found' })} onConfirm={vi.fn()} onClose={vi.fn()} />)
    expect(screen.getByRole('alert')).toHaveTextContent('Plan not found')
  })
})

describe('form controls', () => {
  it('TextField links label, error and aria-invalid', () => {
    render(<TextField label="Name" value="" onChange={vi.fn()} error="Name is required" required />)
    const input = screen.getByLabelText('Name')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAttribute('aria-required', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('Name is required')
    expect(input.getAttribute('aria-describedby')).toBe(screen.getByRole('alert').id)
  })

  it('shows hints when there is no error and forwards changes', async () => {
    const onChange = vi.fn()
    render(<NumberField label="Age" value="" onChange={onChange} hint="Whole years" />)
    expect(screen.getByText('Whole years')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Age'), '5')
    expect(onChange).toHaveBeenCalledWith('5')
  })

  it('SelectField / CheckboxField / FormActions', async () => {
    const onSel = vi.fn()
    const onChk = vi.fn()
    const onCancel = vi.fn()
    render(
      <form>
        <SelectField label="Mode" value="a" onChange={onSel} options={[{ value: 'a', label: 'A' }, { value: 'b', label: 'B' }]} />
        <CheckboxField label="Liquid" checked={false} onChange={onChk} />
        <FormActions submitLabel="Go" onCancel={onCancel} />
      </form>,
    )
    await userEvent.selectOptions(screen.getByLabelText('Mode'), 'b')
    expect(onSel).toHaveBeenCalledWith('b')
    await userEvent.click(screen.getByLabelText('Liquid'))
    expect(onChk).toHaveBeenCalledWith(true)
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Go' })).toHaveAttribute('type', 'submit')
  })

  it('Loading / Empty blocks', () => {
    render(<><LoadingBlock label="Loading things" /><EmptyBlock>Nothing here</EmptyBlock></>)
    expect(screen.getByRole('status')).toHaveTextContent('Loading things')
    expect(screen.getByText('Nothing here')).toBeInTheDocument()
  })
})
