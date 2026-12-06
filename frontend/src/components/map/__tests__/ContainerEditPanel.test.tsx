import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Plant } from '../../../api/garden'
import ContainerEditPanel from '../ContainerEditPanel'

type Props = Parameters<typeof ContainerEditPanel>[0]

const plants = [
  { id: 1, name: 'Basil' },
  { id: 2, name: 'Mint' },
] as Plant[]

const FIELD_LABELS = [
  'Name', 'X (inches)', 'Y (inches)', 'Width (inches)', 'Height (inches)', 'Shape', 'Plant', 'Planted',
]

function makeProps(overrides: Partial<Props> = {}): Props {
  return {
    title: 'Pot',
    plants,
    editName: 'Pot (renamed)',
    editX: '100',
    editY: '10',
    editW: '12',
    editH: '14',
    editShape: 'circle',
    editPlantId: '2',
    editPlantedDate: '2026-04-02',
    busy: false,
    canSave: true,
    editError: null,
    onNameChange: vi.fn(),
    onXChange: vi.fn(),
    onYChange: vi.fn(),
    onWChange: vi.fn(),
    onHChange: vi.fn(),
    onShapeChange: vi.fn(),
    onPlantIdChange: vi.fn(),
    onPlantedDateChange: vi.fn(),
    onSave: vi.fn(),
    onCancel: vi.fn(),
    onDelete: vi.fn(),
    ...overrides,
  }
}

describe('ContainerEditPanel', () => {
  it('shows the saved name as title and every field with its value', () => {
    render(<ContainerEditPanel {...makeProps()} />)
    expect(screen.getByText('Edit Pot')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('Pot (renamed)')
    expect(screen.getByLabelText('X (inches)')).toHaveValue(100)
    expect(screen.getByLabelText('Y (inches)')).toHaveValue(10)
    expect(screen.getByLabelText('Width (inches)')).toHaveValue(12)
    expect(screen.getByLabelText('Height (inches)')).toHaveValue(14)
    expect(screen.getByLabelText('Shape')).toHaveValue('circle')
    expect(screen.getByLabelText('Plant')).toHaveValue('2')
    expect(screen.getByRole('option', { name: '— none —' })).toBeInTheDocument()
    expect(screen.getByLabelText('Planted')).toHaveValue('2026-04-02')
    expect(screen.getByLabelText('Planted')).toBeEnabled()
    for (const name of ['Save', 'Cancel', 'Delete container']) {
      expect(screen.getByRole('button', { name })).toBeEnabled()
    }
  })

  it('disables the Planted date when no plant is chosen', () => {
    render(<ContainerEditPanel {...makeProps({ editPlantId: '', editPlantedDate: '' })} />)
    expect(screen.getByLabelText('Planted')).toBeDisabled()
    expect(screen.getByLabelText('Plant')).toBeEnabled()
  })

  it('calls each onChange with the typed or chosen value', async () => {
    const user = userEvent.setup()
    const props = makeProps({ editName: '', editX: '', editY: '', editW: '', editH: '', editShape: 'rectangle', editPlantId: '' })
    render(<ContainerEditPanel {...props} />)
    await user.type(screen.getByLabelText('Name'), 'P')
    expect(props.onNameChange).toHaveBeenLastCalledWith('P')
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
    await user.selectOptions(screen.getByLabelText('Plant'), 'Basil')
    expect(props.onPlantIdChange).toHaveBeenLastCalledWith('1')
  })

  it('passes the chosen date to onPlantedDateChange', () => {
    const props = makeProps()
    render(<ContainerEditPanel {...props} />)
    // Date inputs don't take typed keystrokes reliably in jsdom; set the value directly.
    fireEvent.change(screen.getByLabelText('Planted'), { target: { value: '2026-06-02' } })
    expect(props.onPlantedDateChange).toHaveBeenLastCalledWith('2026-06-02')
  })

  it('calls onSave, onCancel and onDelete', async () => {
    const user = userEvent.setup()
    const props = makeProps()
    render(<ContainerEditPanel {...props} />)
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    await user.click(screen.getByRole('button', { name: 'Delete container' }))
    expect(props.onSave).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)
    expect(props.onDelete).toHaveBeenCalledTimes(1)
  })

  it('disables every input and button while busy, and shows "Saving…"', () => {
    render(<ContainerEditPanel {...makeProps({ busy: true, canSave: false })} />)
    for (const label of FIELD_LABELS) expect(screen.getByLabelText(label)).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Delete container' })).toBeDisabled()
  })

  it('disables Save when canSave is false', () => {
    render(<ContainerEditPanel {...makeProps({ canSave: false })} />)
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('renders editError only when provided', () => {
    const msg = 'Would overlap Bed A on the garden map'
    const { rerender } = render(<ContainerEditPanel {...makeProps()} />)
    expect(screen.queryByText(msg)).not.toBeInTheDocument()
    rerender(<ContainerEditPanel {...makeProps({ editError: msg })} />)
    expect(screen.getByText(msg)).toBeInTheDocument()
  })
})
