import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import BedEditPanel from '../BedEditPanel'

type Props = Parameters<typeof BedEditPanel>[0]

const DIM_LABELS = ['X (inches)', 'Y (inches)', 'Width (inches)', 'Height (inches)']

function makeProps(overrides: Partial<Props> = {}): Props {
  return {
    name: 'Bed A',
    editX: '10',
    editY: '12',
    editW: '48',
    editH: '24',
    busy: false,
    canSave: true,
    editError: null,
    onXChange: vi.fn(),
    onYChange: vi.fn(),
    onWChange: vi.fn(),
    onHChange: vi.fn(),
    onSave: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  }
}

describe('BedEditPanel', () => {
  it('shows the title and the four dimension fields with their values', () => {
    render(<BedEditPanel {...makeProps()} />)
    expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
    expect(screen.getByLabelText('X (inches)')).toHaveValue(10)
    expect(screen.getByLabelText('Y (inches)')).toHaveValue(12)
    expect(screen.getByLabelText('Width (inches)')).toHaveValue(48)
    expect(screen.getByLabelText('Height (inches)')).toHaveValue(24)
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('calls each onChange with the typed value', async () => {
    const user = userEvent.setup()
    // Start empty: the mocked onChange never updates the value prop, so a single
    // keystroke is the whole value passed to the callback.
    const props = makeProps({ editX: '', editY: '', editW: '', editH: '' })
    render(<BedEditPanel {...props} />)
    await user.type(screen.getByLabelText('X (inches)'), '3')
    expect(props.onXChange).toHaveBeenLastCalledWith('3')
    await user.type(screen.getByLabelText('Y (inches)'), '5')
    expect(props.onYChange).toHaveBeenLastCalledWith('5')
    await user.type(screen.getByLabelText('Width (inches)'), '7')
    expect(props.onWChange).toHaveBeenLastCalledWith('7')
    await user.type(screen.getByLabelText('Height (inches)'), '9')
    expect(props.onHChange).toHaveBeenLastCalledWith('9')
  })

  it('calls onSave and onCancel', async () => {
    const user = userEvent.setup()
    const props = makeProps()
    render(<BedEditPanel {...props} />)
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(props.onSave).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)
  })

  it('disables every input and button while busy, and shows "Saving…"', () => {
    render(<BedEditPanel {...makeProps({ busy: true, canSave: false })} />)
    for (const label of DIM_LABELS) expect(screen.getByLabelText(label)).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  })

  it('disables Save when canSave is false', () => {
    render(<BedEditPanel {...makeProps({ canSave: false })} />)
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('renders editError only when provided', () => {
    const msg = 'Would overlap Pot on the garden map'
    const { rerender } = render(<BedEditPanel {...makeProps()} />)
    expect(screen.queryByText(msg)).not.toBeInTheDocument()
    rerender(<BedEditPanel {...makeProps({ editError: msg })} />)
    expect(screen.getByText(msg)).toBeInTheDocument()
  })
})
