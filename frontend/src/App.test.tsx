import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { getMe, login, logout, type User } from './api/auth'
import { ApiError } from './api/client'
import App from './App'

vi.mock('./api/auth')

// The four pages are replaced with minimal stubs so these tests exercise only
// App's auth gate and routing. vi.mock factories are hoisted above imports, so
// each stub imports useNavigate inside its own factory.
vi.mock('./components/DashboardPage', async () => {
  const { useNavigate } = await import('react-router-dom')
  return {
    default: function DashboardStub({ onLogout }: { onLogout: () => void }) {
      const navigate = useNavigate()
      return (
        <div>
          <h1>Dashboard stub</h1>
          <button onClick={() => navigate('/garden')}>Go to garden</button>
          <button onClick={onLogout}>Sign out</button>
        </div>
      )
    },
  }
})
vi.mock('./components/GardenPage', async () => {
  const { useNavigate } = await import('react-router-dom')
  return {
    default: function GardenStub({ onLogout }: { onLogout: () => void }) {
      const navigate = useNavigate()
      return (
        <div>
          <h1>Garden stub</h1>
          <button onClick={() => navigate('/settings')}>Go to settings</button>
          <button onClick={onLogout}>Sign out</button>
        </div>
      )
    },
  }
})
vi.mock('./components/GardenMapPage', () => ({
  default: () => <h1>Garden map stub</h1>,
}))
vi.mock('./components/SettingsPage', () => ({
  default: () => <h1>Settings stub</h1>,
}))

const USER: User = { id: 1, username: 'alice', zone: '6a', created_at: '2026-01-01T00:00:00Z' }

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('App routing', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  describe('when logged in', () => {
    beforeEach(() => {
      vi.mocked(getMe).mockResolvedValue(USER)
    })

    it.each([
      ['/', 'Dashboard stub'],
      ['/garden', 'Garden stub'],
      ['/garden-map', 'Garden map stub'],
      ['/settings', 'Settings stub'],
    ])('renders the page for %s', async (path, heading) => {
      renderAt(path)
      expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument()
    })

    it('redirects an unknown path to the dashboard', async () => {
      renderAt('/nope')
      expect(await screen.findByRole('heading', { name: 'Dashboard stub' })).toBeInTheDocument()
    })

    it('changes page when a page navigates', async () => {
      const user = userEvent.setup()
      renderAt('/')

      await user.click(await screen.findByRole('button', { name: 'Go to garden' }))
      expect(screen.getByRole('heading', { name: 'Garden stub' })).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Go to settings' }))
      expect(screen.getByRole('heading', { name: 'Settings stub' })).toBeInTheDocument()
    })

    it('after logout, logging in again lands on the dashboard, not the last page', async () => {
      vi.mocked(logout).mockResolvedValue()
      vi.mocked(login).mockResolvedValue(USER)
      const user = userEvent.setup()
      renderAt('/garden')

      await user.click(await screen.findByRole('button', { name: 'Sign out' }))
      expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()

      await user.type(screen.getByLabelText('Username'), 'alice')
      await user.type(screen.getByLabelText('Password'), 'password123')
      await user.click(screen.getByRole('button', { name: 'Sign in' }))

      expect(await screen.findByRole('heading', { name: 'Dashboard stub' })).toBeInTheDocument()
    })
  })

  describe('when logged out', () => {
    beforeEach(() => {
      vi.mocked(getMe).mockRejectedValue(new ApiError(401, 'Not authenticated.'))
    })

    it.each(['/', '/garden', '/garden-map', '/settings', '/nope'])(
      'shows the login screen at %s',
      async path => {
        renderAt(path)
        expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
        expect(screen.queryByRole('heading', { name: /stub/ })).not.toBeInTheDocument()
      },
    )
  })
})
