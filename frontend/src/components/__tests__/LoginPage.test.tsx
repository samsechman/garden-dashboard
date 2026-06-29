import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { login } from '../../api/auth'
import { ApiError } from '../../api/client'
import LoginPage from '../LoginPage'

vi.mock('../../api/auth')

describe('LoginPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('renders username field, password field, and Sign in button', () => {
    render(<LoginPage onLogin={vi.fn()} onRegister={vi.fn()} />)

    expect(screen.getByLabelText('Username')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('renders successMessage with role="status" when provided', () => {
    render(
      <LoginPage
        onLogin={vi.fn()}
        onRegister={vi.fn()}
        successMessage="Account created — please sign in."
      />,
    )

    expect(screen.getByRole('status')).toHaveTextContent(
      'Account created — please sign in.',
    )
  })

  it('calls onLogin with the user object on successful login', async () => {
    const mockUser = { id: 1, username: 'alice', zone: '6a', created_at: '2026-01-01T00:00:00Z' }
    vi.mocked(login).mockResolvedValue(mockUser)
    const onLogin = vi.fn()
    const user = userEvent.setup()

    render(<LoginPage onLogin={onLogin} onRegister={vi.fn()} />)

    await user.type(screen.getByLabelText('Username'), 'alice')
    await user.type(screen.getByLabelText('Password'), 'password123')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(onLogin).toHaveBeenCalledOnce()
    expect(onLogin).toHaveBeenCalledWith(mockUser)
  })

  it('renders ApiError message with role="alert" and does not call onLogin', async () => {
    vi.mocked(login).mockRejectedValue(new ApiError(401, 'Invalid credentials.'))
    const onLogin = vi.fn()
    const user = userEvent.setup()

    render(<LoginPage onLogin={onLogin} onRegister={vi.fn()} />)

    await user.type(screen.getByLabelText('Username'), 'alice')
    await user.type(screen.getByLabelText('Password'), 'wrongpass')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Invalid credentials.')
    expect(onLogin).not.toHaveBeenCalled()
  })
})
