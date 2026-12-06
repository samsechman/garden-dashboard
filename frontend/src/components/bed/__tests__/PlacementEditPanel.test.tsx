import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import PlacementEditPanel from '../PlacementEditPanel'

type Props = Parameters<typeof PlacementEditPanel>[0]

function makeProps(overrides: Partial<Props> = {}): Props {
  return {
    plantName: 'Basil',
    editX: '10',
    editY: '12',
    editW: '6',
    editH: '4',
    editShape: 'rectangle',
    busy: false,
    canSave: true,
    editError: null,
    onXChange: vi.fn(),
    onYChange: vi.fn(),
    onWChange: vi.fn(),
    onHChange: vi.fn(),
    onShapeChange: vi.fn(),
    onSave: vi.fn(),
    onCancel: vi.fn(),
    onRemove: vi.fn(),
    ...overrides,
  }
}

describe('PlacementEditPanel', () => {
  it('shows the title and every field with its label and value', () => {
    render(<PlacementEditPanel {...makeProps()} />)
    expect(screen.getByText('Edit Basil')).toBeInTheDocument()
    expect(screen.getByLabelText('X (inches)')).toHaveValue(10)
    expect(screen.getByLabelText('Y (inches)')).toHaveValue(12)
    expect(screen.getByLabelText('Width (inches)')).toHaveValue(6)
    expect(screen.getByLabelText('Height (inches)')).toHaveValue(4)
    expect(screen.getByLabelText('Shape')).toHaveValue('rectangle')
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Remove plant' })).toBeEnabled()
  })

  it('calls each onChange with the typed value', async () => {
    const user = userEvent.setup()
    // Start empty: the mocked onChange never updates the value prop, so a single
    // keystroke is the whole value passed to the callback.
    const props = makeProps({ editX: '', editY: '', editW: '', editH: '' })
    render(<PlacementEditPanel {...props} />)

    await user.type(screen.getByLabelText('X (inches)'), '3')
    expect(props.onXChange).toHaveBeenLastCalledWith('3')
    await user.type(screen.getByLabelText('Y (inches)'), '5')
    expect(props.onYChange).toHaveBeenLastCalledWith('5')
    await user.type(screen.getByLabelText('Width (inches)'), '7')
    expect(props.onWChange).toHaveBeenLastCalledWith('7')
    await user.type(screen.getByLabelText('Height (inches)'), '9')
    expect(props.onHChange).toHaveBeenLastCalledWith('9')
    await user.selectOptions(screen.getByLabelText('Shape'), 'circle')
    expect(props.onShapeChange).toHaveBeenLastCalledWith('circle')
  })

  it('calls onSave, onCancel and onRemove', async () => {
    const user = userEvent.setup()
    const props = makeProps()
    render(<PlacementEditPanel {...props} />)
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    await user.click(screen.getByRole('button', { name: 'Remove plant' }))
    expect(props.onSave).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)
    expect(props.onRemove).toHaveBeenCalledTimes(1)
  })

  it('disables every input and button while busy, and shows "Saving…"', () => {
    render(<PlacementEditPanel {...makeProps({ busy: true, canSave: false })} />)
    for (const label of ['X (inches)', 'Y (inches)', 'Width (inches)', 'Height (inches)', 'Shape']) {
      expect(screen.getByLabelText(label)).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Remove plant' })).toBeDisabled()
  })

  it('disables Save when canSave is false', () => {
    render(<PlacementEditPanel {...makeProps({ canSave: false })} />)
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('renders editError only when provided', () => {
    const { rerender } = render(<PlacementEditPanel {...makeProps()} />)
    expect(screen.queryByText('Would overlap another plant')).not.toBeInTheDocument()
    rerender(<PlacementEditPanel {...makeProps({ editError: 'Would overlap another plant' })} />)
    expect(screen.getByText('Would overlap another plant')).toBeInTheDocument()
  })
})
