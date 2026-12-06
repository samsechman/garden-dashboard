import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Plant } from '../../../api/garden'
import AddFlowPanel from '../AddFlowPanel'
import AddBedForm from '../AddBedForm'
import AddContainerForm from '../AddContainerForm'

const plants = [
  { id: 1, name: 'Basil' },
  { id: 2, name: 'Mint' },
] as Plant[]

describe('AddFlowPanel', () => {
  it('shows the position, the chooser when asked, and the children after it', async () => {
    const user = userEvent.setup()
    const props = {
      x: 12.34,
      y: 5,
      onChooseBed: vi.fn(),
      onChooseContainer: vi.fn(),
      onCancel: vi.fn(),
    }
    const { rerender } = render(
      <AddFlowPanel {...props} showChooser>
        {null}
      </AddFlowPanel>,
    )
    expect(screen.getByText('At 12.3", 5.0"')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add Bed here' }))
    await user.click(screen.getByRole('button', { name: 'Add Container here' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(props.onChooseBed).toHaveBeenCalledTimes(1)
    expect(props.onChooseContainer).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)

    rerender(
      <AddFlowPanel {...props} showChooser={false}>
        <p>form here</p>
      </AddFlowPanel>,
    )
    expect(screen.queryByRole('button', { name: 'Add Bed here' })).not.toBeInTheDocument()
    expect(screen.getByText('form here')).toBeInTheDocument()
  })
})

describe('AddBedForm', () => {
  type Props = Parameters<typeof AddBedForm>[0]
  function makeProps(overrides: Partial<Props> = {}): Props {
    return {
      name: 'North bed',
      width: '48',
      height: '24',
      busy: false,
      canAdd: true,
      overlapError: null,
      onNameChange: vi.fn(),
      onWidthChange: vi.fn(),
      onHeightChange: vi.fn(),
      onAdd: vi.fn(),
      onCancel: vi.fn(),
      ...overrides,
    }
  }

  it('shows every field with its label and value', () => {
    render(<AddBedForm {...makeProps()} />)
    expect(screen.getByLabelText('Name')).toHaveValue('North bed')
    expect(screen.getByLabelText('Width (inches)')).toHaveValue(48)
    expect(screen.getByLabelText('Height (inches)')).toHaveValue(24)
    expect(screen.getByRole('button', { name: 'Add Bed' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('calls each onChange with the typed value', async () => {
    const user = userEvent.setup()
    const props = makeProps({ name: '', width: '', height: '' })
    render(<AddBedForm {...props} />)
    await user.type(screen.getByLabelText('Name'), 'N')
    expect(props.onNameChange).toHaveBeenLastCalledWith('N')
    await user.type(screen.getByLabelText('Width (inches)'), '7')
    expect(props.onWidthChange).toHaveBeenLastCalledWith('7')
    await user.type(screen.getByLabelText('Height (inches)'), '9')
    expect(props.onHeightChange).toHaveBeenLastCalledWith('9')
  })

  it('calls onAdd and onCancel', async () => {
    const user = userEvent.setup()
    const props = makeProps()
    render(<AddBedForm {...props} />)
    await user.click(screen.getByRole('button', { name: 'Add Bed' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(props.onAdd).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)
  })

  it('disables every input and button while busy, and shows "Adding…"', () => {
    render(<AddBedForm {...makeProps({ busy: true, canAdd: false })} />)
    for (const label of ['Name', 'Width (inches)', 'Height (inches)']) {
      expect(screen.getByLabelText(label)).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: 'Adding…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  })

  it('disables Add Bed when canAdd is false', () => {
    render(<AddBedForm {...makeProps({ canAdd: false })} />)
    expect(screen.getByRole('button', { name: 'Add Bed' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('renders overlapError only when provided', () => {
    const msg = 'Would overlap Pot on the garden map'
    const { rerender } = render(<AddBedForm {...makeProps()} />)
    expect(screen.queryByText(msg)).not.toBeInTheDocument()
    rerender(<AddBedForm {...makeProps({ overlapError: msg })} />)
    expect(screen.getByText(msg)).toBeInTheDocument()
  })
})

describe('AddContainerForm', () => {
  type Props = Parameters<typeof AddContainerForm>[0]
  function makeProps(overrides: Partial<Props> = {}): Props {
    return {
      plants,
      name: 'Pot',
      width: '12',
      height: '14',
      shape: 'circle',
      plantId: '2',
      plantedDate: '2026-04-02',
      busy: false,
      canAdd: true,
      overlapError: null,
      onNameChange: vi.fn(),
      onWidthChange: vi.fn(),
      onHeightChange: vi.fn(),
      onShapeChange: vi.fn(),
      onPlantIdChange: vi.fn(),
      onPlantedDateChange: vi.fn(),
      onAdd: vi.fn(),
      onCancel: vi.fn(),
      ...overrides,
    }
  }

  it('shows every field with its label and value', () => {
    render(<AddContainerForm {...makeProps()} />)
    expect(screen.getByLabelText('Name')).toHaveValue('Pot')
    expect(screen.getByLabelText('Width (inches)')).toHaveValue(12)
    expect(screen.getByLabelText('Height (inches)')).toHaveValue(14)
    expect(screen.getByLabelText('Shape')).toHaveValue('circle')
    expect(screen.getByLabelText('Plant (optional)')).toHaveValue('2')
    expect(screen.getByRole('option', { name: '— none —' })).toBeInTheDocument()
    expect(screen.getByLabelText('Planted')).toHaveValue('2026-04-02')
    expect(screen.getByLabelText('Planted')).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Add Container' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('disables the Planted date when no plant is chosen', () => {
    render(<AddContainerForm {...makeProps({ plantId: '', plantedDate: '' })} />)
    expect(screen.getByLabelText('Planted')).toBeDisabled()
  })

  it('calls each onChange with the typed or chosen value', async () => {
    const user = userEvent.setup()
    const props = makeProps({ name: '', width: '', height: '', shape: 'rectangle', plantId: '' })
    render(<AddContainerForm {...props} />)
    await user.type(screen.getByLabelText('Name'), 'P')
    expect(props.onNameChange).toHaveBeenLastCalledWith('P')
    await user.type(screen.getByLabelText('Width (inches)'), '7')
    expect(props.onWidthChange).toHaveBeenLastCalledWith('7')
    await user.type(screen.getByLabelText('Height (inches)'), '9')
    expect(props.onHeightChange).toHaveBeenLastCalledWith('9')
    await user.selectOptions(screen.getByLabelText('Shape'), 'circle')
    expect(props.onShapeChange).toHaveBeenLastCalledWith('circle')
    await user.selectOptions(screen.getByLabelText('Plant (optional)'), 'Basil')
    expect(props.onPlantIdChange).toHaveBeenLastCalledWith('1')
  })

  it('passes the chosen date to onPlantedDateChange', () => {
    const props = makeProps()
    render(<AddContainerForm {...props} />)
    // Date inputs don't take typed keystrokes reliably in jsdom; set the value directly.
    fireEvent.change(screen.getByLabelText('Planted'), { target: { value: '2026-06-02' } })
    expect(props.onPlantedDateChange).toHaveBeenLastCalledWith('2026-06-02')
  })

  it('calls onAdd and onCancel', async () => {
    const user = userEvent.setup()
    const props = makeProps()
    render(<AddContainerForm {...props} />)
    await user.click(screen.getByRole('button', { name: 'Add Container' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(props.onAdd).toHaveBeenCalledTimes(1)
    expect(props.onCancel).toHaveBeenCalledTimes(1)
  })

  it('disables every input and button while busy, and shows "Adding…"', () => {
    render(<AddContainerForm {...makeProps({ busy: true, canAdd: false })} />)
    for (const label of ['Name', 'Width (inches)', 'Height (inches)', 'Shape', 'Plant (optional)', 'Planted']) {
      expect(screen.getByLabelText(label)).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: 'Adding…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  })

  it('disables Add Container when canAdd is false', () => {
    render(<AddContainerForm {...makeProps({ canAdd: false })} />)
    expect(screen.getByRole('button', { name: 'Add Container' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('renders overlapError only when provided', () => {
    const msg = 'Would overlap Bed A on the garden map'
    const { rerender } = render(<AddContainerForm {...makeProps()} />)
    expect(screen.queryByText(msg)).not.toBeInTheDocument()
    rerender(<AddContainerForm {...makeProps({ overlapError: msg })} />)
    expect(screen.getByText(msg)).toBeInTheDocument()
  })
})
