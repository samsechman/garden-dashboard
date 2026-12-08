import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { getMe } from '../../api/auth'
import { ApiError } from '../../api/client'
import App from '../../App'
import AppShell from '../AppShell'

vi.mock('../../api/auth')

const LINKS: [string, string][] = [
  ['Today', '/'],
  ['Garden', '/garden'],
  ['Map', '/garden-map'],
  ['Settings', '/settings'],
]

function renderShellAt(path: string, onLogout = () => {}) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<AppShell onLogout={onLogout} />}>
          <Route path="/" element={<h1>Today page</h1>} />
          <Route path="/garden" element={<h1>Garden page</h1>} />
          <Route path="/garden-map" element={<h1>Map page</h1>} />
          <Route path="/settings" element={<h1>Settings page</h1>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

function mainNav() {
  return screen.getByRole('navigation', { name: 'Main' })
}

describe('AppShell', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('renders one main nav with the four links and their routes', () => {
    renderShellAt('/')
    expect(screen.getAllByRole('navigation')).toHaveLength(1)
    const links = within(mainNav()).getAllByRole('link')
    expect(links.map(l => [l.textContent, l.getAttribute('href')])).toEqual(LINKS)
  })

  it.each(LINKS)('marks only %s as current at %s', (label, path) => {
    renderShellAt(path)
    for (const [other] of LINKS) {
      const link = within(mainNav()).getByRole('link', { name: other })
      if (other === label) {
        expect(link).toHaveAttribute('aria-current', 'page')
        expect(link).toHaveClass('is-active')
      } else {
        expect(link).not.toHaveAttribute('aria-current')
        expect(link).not.toHaveClass('is-active')
      }
    }
  })

  it('navigates when a link is clicked', async () => {
    const user = userEvent.setup()
    renderShellAt('/')
    await user.click(within(mainNav()).getByRole('link', { name: 'Map' }))
    expect(screen.getByRole('heading', { name: 'Map page' })).toBeInTheDocument()
    expect(within(mainNav()).getByRole('link', { name: 'Map' })).toHaveAttribute('aria-current', 'page')
  })

  it('calls the sign-out handler', async () => {
    const user = userEvent.setup()
    const onLogout = vi.fn()
    renderShellAt('/garden', onLogout)
    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(onLogout).toHaveBeenCalledTimes(1)
  })

  it('renders the child route inside <main>', () => {
    renderShellAt('/settings')
    expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Settings page' })).toBeInTheDocument()
    expect(within(screen.getByRole('main')).queryByRole('navigation')).not.toBeInTheDocument()
  })

  it('is not shown on the login screen', async () => {
    vi.mocked(getMe).mockRejectedValue(new ApiError(401, 'Not authenticated.'))
    render(
      <MemoryRouter initialEntries={['/garden']}>
        <App />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
  })
})
