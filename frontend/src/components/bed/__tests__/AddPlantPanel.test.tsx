import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Plant } from '../../../api/garden'
import AddPlantPanel from '../AddPlantPanel'

type Props = Parameters<typeof AddPlantPanel>[0]

const plants = [
  { id: 1, name: 'Basil' },
  { id: 2, name: 'Mint' },
] as Plant[]

function makeProps(overrides: Partial<Props> = {}): Props {
  return {
    x: 12.34,
    y: 5,
    plants,
    plantId: '2',
    width: '6',
    height: '4',
    shape: 'circle',
    date: '2026-05-01',
    busy: false,
    canAdd: true,
    addError: null,
    onPlantIdChange: vi.fn(),
    onWidthChange: vi.fn(),
    onHeightChange: vi.fn(),
    onShapeChange: vi.fn(),
    onDateChange: vi.fn(),
    onAdd: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  }
}

describe('AddPlantPanel', () => {
  it('shows the click position and every field with its label and value', () => {
    render(<AddPlantPanel {...makeProps()} />)
    expect(screen.getByText('Add plant — 12.3", 5.0"')).toBeInTheDocument()
    expect(screen.getByLabelText('Plant')).toHaveValue('2')
    expect(screen.getByRole('option', { name: '— choose —' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Basil' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Mint' })).toBeInTheDocument()
    expect(screen.getByLabelText('Width (inches)')).toHaveValue(6)
    expect(screen.getByLabelText('Height (inches)')).toHaveValue(4)
    expect(screen.getByLabelText('Shape')).toHaveValue('circle')
    expect(screen.getByLabelText('Planted')).toHaveValue('2026-05-01')
    expect(screen.getByRole('button', { name: 'Add Plant' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('calls each onChange with the typed or chosen value', async () => {
    const user = userEvent.setup()
    const props = makeProps({ plantId: '', width: '', height: '', shape: 'rectangle' })
    render(<AddPlantPanel {...props} />)

    await user.selectOptions(screen.getByLabelText('Plant'), 'Basil')
    expect(props.onPlantIdChange).toHaveBeenLastCalledWith('1')
    await user.type(screen.getByLabelText('Width (inches)'), '7')
    expect(props.onWidthChange).toHaveBeenLastCalledWith('7')
    await user.type(screen.getByLabelText('Height (inches)'), '9')
    expect(props.onHeightChange).toHaveBeenLastCalledWith('9')
    await user.selectOptions(screen.getByLabelText('Shape'), 'circle')
    expect(props.onShapeChange).toHaveBeenLastCalledWith('circle')
    // Date inputs don't take typed keystrokes reliably in jsdom; set the value directly.
    fireEvent.change(screen.getByLabelText('Planted'), { target: { value: '2026-06-02' } })
    expect(props.onDateChange).toHaveBeenLastCalledWith('2026-06-02')
  })

  it('calls onAdd and onCancel', async () => {
    const user = userEvent.setup()
    const props = makeProps()
    render(<AddPlantPanel {...props} />)
    await user.click(screen.getByRole('button', { name: 'Add Plant' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(props.onAdd).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)
  })

  it('disables every input and button while busy, and shows "Adding…"', () => {
    render(<AddPlantPanel {...makeProps({ busy: true, canAdd: false })} />)
    for (const label of ['Plant', 'Width (inches)', 'Height (inches)', 'Shape', 'Planted']) {
      expect(screen.getByLabelText(label)).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: 'Adding…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  })

  it('disables Add Plant when canAdd is false', () => {
    render(<AddPlantPanel {...makeProps({ canAdd: false })} />)
    expect(screen.getByRole('button', { name: 'Add Plant' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('renders addError only when provided', () => {
    const { rerender } = render(<AddPlantPanel {...makeProps()} />)
    expect(screen.queryByText('Would go outside the bed')).not.toBeInTheDocument()
    rerender(<AddPlantPanel {...makeProps({ addError: 'Would go outside the bed' })} />)
    expect(screen.getByText('Would go outside the bed')).toBeInTheDocument()
  })
})
