import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { getSettings, patchSettings, type SettingsData } from '../../api/settings'
import { ApiError } from '../../api/client'
import SettingsPage from '../SettingsPage'

// Keep the real VALID_ZONES; mock only the network calls.
vi.mock('../../api/settings', async importOriginal => ({
  ...(await importOriginal<typeof import('../../api/settings')>()),
  getSettings: vi.fn(),
  patchSettings: vi.fn(),
}))

const LOADED: SettingsData = {
  username: 'gardener',
  zone: '7b',
  has_api_key: false,
  location: 'Westborough, MA',
}

function renderPage() {
  return render(
    <MemoryRouter>
      <SettingsPage onLogout={() => {}} />
    </MemoryRouter>,
  )
}

async function clickSave() {
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Save settings' })))
}

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('shows loading, then the form with the loaded zone and location', async () => {
    vi.mocked(getSettings).mockResolvedValue(LOADED)
    renderPage()

    expect(screen.getByText('Loading…')).toBeInTheDocument()

    expect(await screen.findByLabelText('City / Region')).toHaveValue('Westborough, MA')
    expect(screen.getByLabelText('USDA Zone')).toHaveValue('7b')
    expect(screen.getByText('gardener')).toBeInTheDocument()
    expect(screen.queryByText('Loading…')).not.toBeInTheDocument()
  })

  it('saving sends the edited values and shows the success message', async () => {
    vi.mocked(getSettings).mockResolvedValue(LOADED)
    vi.mocked(patchSettings).mockResolvedValue({ ...LOADED, zone: '5a', location: 'Boston, MA' })
    renderPage()

    fireEvent.change(await screen.findByLabelText('City / Region'), { target: { value: '  Boston, MA ' } })
    fireEvent.change(screen.getByLabelText('USDA Zone'), { target: { value: '5a' } })
    fireEvent.change(screen.getByLabelText('New API key'), { target: { value: ' key-123 ' } })
    await clickSave()

    expect(patchSettings).toHaveBeenCalledTimes(1)
    expect(patchSettings).toHaveBeenCalledWith({ zone: '5a', location: 'Boston, MA', api_key: 'key-123' })
    expect(screen.getByRole('status')).toHaveTextContent('Settings saved.')
    expect(screen.getByLabelText('City / Region')).toHaveValue('Boston, MA')
    expect(screen.getByLabelText('USDA Zone')).toHaveValue('5a')
  })

  it('a failed save shows the error and keeps the typed values', async () => {
    vi.mocked(getSettings).mockResolvedValue(LOADED)
    vi.mocked(patchSettings).mockRejectedValue(new ApiError(422, 'Unknown zone.'))
    renderPage()

    fireEvent.change(await screen.findByLabelText('City / Region'), { target: { value: 'Boston, MA' } })
    fireEvent.change(screen.getByLabelText('USDA Zone'), { target: { value: '5a' } })
    fireEvent.change(screen.getByLabelText('New API key'), { target: { value: 'key-123' } })
    await clickSave()

    expect(screen.getByRole('alert')).toHaveTextContent('Unknown zone.')
    expect(screen.getByLabelText('City / Region')).toHaveValue('Boston, MA')
    expect(screen.getByLabelText('USDA Zone')).toHaveValue('5a')
    expect(screen.getByLabelText('New API key')).toHaveValue('key-123')
    expect(screen.getByRole('button', { name: 'Save settings' })).toBeEnabled()
  })

  it('when the load fails, shows only the failure message: no form fields and no Save button', async () => {
    vi.mocked(getSettings).mockRejectedValue(new Error('network down'))
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load settings. Please try again.')
    expect(screen.queryByLabelText('USDA Zone')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('City / Region')).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save settings' })).not.toBeInTheDocument()
  })

  it('when the load fails, the settings are never saved', async () => {
    vi.mocked(getSettings).mockRejectedValue(new Error('network down'))
    renderPage()
    await screen.findByRole('alert')

    // Try to save the way a user would, if the page offers a way to.
    const save = screen.queryByRole('button', { name: 'Save settings' })
    if (save) await act(async () => fireEvent.click(save))

    expect(patchSettings).not.toHaveBeenCalled()
  })
})
