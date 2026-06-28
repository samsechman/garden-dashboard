import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { register } from '../../api/auth'
import { ApiError } from '../../api/client'
import RegisterPage from '../RegisterPage'

vi.mock('../../api/auth')

// Username and Password labels include hint-text spans, so their accessible
// names are e.g. "Username 3–50 characters…". Anchored regexes match the
// label prefix without the hint suffix; "Confirm password" has no hint.
const USERNAME = /^Username/
const PASSWORD = /^Password/
const CONFIRM = 'Confirm password'

describe('RegisterPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('renders username, password, confirm-password fields and Create account button', () => {
    render(<RegisterPage onBack={vi.fn()} onRegistered={vi.fn()} />)

    expect(screen.getByLabelText(USERNAME)).toBeInTheDocument()
    expect(screen.getByLabelText(PASSWORD)).toBeInTheDocument()
    expect(screen.getByLabelText(CONFIRM)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create account' })).toBeInTheDocument()
  })

  it('shows a client-side error and does not call register() when passwords do not match', async () => {
    const user = userEvent.setup()

    render(<RegisterPage onBack={vi.fn()} onRegistered={vi.fn()} />)

    await user.type(screen.getByLabelText(USERNAME), 'alice')
    await user.type(screen.getByLabelText(PASSWORD), 'pass1234')
    await user.type(screen.getByLabelText(CONFIRM), 'different')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Passwords do not match.')
    expect(vi.mocked(register)).not.toHaveBeenCalled()
  })

  it('calls onRegistered with the trimmed username on successful registration', async () => {
    vi.mocked(register).mockResolvedValue(undefined)
    const onRegistered = vi.fn()
    const user = userEvent.setup()

    render(<RegisterPage onBack={vi.fn()} onRegistered={onRegistered} />)

    await user.type(screen.getByLabelText(USERNAME), '  alice  ')
    await user.type(screen.getByLabelText(PASSWORD), 'pass1234')
    await user.type(screen.getByLabelText(CONFIRM), 'pass1234')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(onRegistered).toHaveBeenCalledOnce()
    expect(onRegistered).toHaveBeenCalledWith('alice')
  })

  it('renders ApiError message with role="alert" on failed registration', async () => {
    vi.mocked(register).mockRejectedValue(new ApiError(409, 'Username already taken.'))
    const onRegistered = vi.fn()
    const user = userEvent.setup()

    render(<RegisterPage onBack={vi.fn()} onRegistered={onRegistered} />)

    await user.type(screen.getByLabelText(USERNAME), 'alice')
    await user.type(screen.getByLabelText(PASSWORD), 'pass1234')
    await user.type(screen.getByLabelText(CONFIRM), 'pass1234')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Username already taken.')
    expect(onRegistered).not.toHaveBeenCalled()
  })
})
