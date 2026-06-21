import { useState } from 'react'
import LoginPage from './components/LoginPage'
import RegisterPage from './components/RegisterPage'
import SettingsPage from './components/SettingsPage'
import GardenPage from './components/GardenPage'
import DashboardPage from './components/DashboardPage'
import './App.css'

type Page = 'dashboard' | 'garden' | 'settings'
type AuthView = 'login' | 'register'

export default function App() {
  const [token, setToken] = useState<string | null>(
    () => localStorage.getItem('auth_token'),
  )
  const [page, setPage] = useState<Page>('dashboard')
  const [authView, setAuthView] = useState<AuthView>('login')
  const [registered, setRegistered] = useState<{ username: string } | null>(null)

  function handleLogin(t: string) {
    localStorage.setItem('auth_token', t)
    setToken(t)
    setPage('dashboard')
    setRegistered(null)
  }

  function handleLogout() {
    localStorage.removeItem('auth_token')
    setToken(null)
    setAuthView('login')
  }

  function handleRegistered(username: string) {
    setRegistered({ username })
    setAuthView('login')
  }

  if (!token) {
    if (authView === 'register') {
      return (
        <RegisterPage
          onBack={() => setAuthView('login')}
          onRegistered={handleRegistered}
        />
      )
    }
    return (
      <LoginPage
        onLogin={handleLogin}
        onRegister={() => { setRegistered(null); setAuthView('register') }}
        prefillUsername={registered?.username}
        successMessage={registered ? 'Account created — please sign in.' : undefined}
      />
    )
  }

  if (page === 'settings') {
    return <SettingsPage onLogout={handleLogout} onNavigate={setPage} />
  }

  if (page === 'garden') {
    return <GardenPage onLogout={handleLogout} onNavigate={setPage} />
  }

  return <DashboardPage onLogout={handleLogout} onNavigate={setPage} />
}
