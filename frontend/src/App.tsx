import { useState, useEffect } from 'react'
import { type User, logout, getMe } from './api/auth'
import LoginPage from './components/LoginPage'
import RegisterPage from './components/RegisterPage'
import SettingsPage from './components/SettingsPage'
import GardenPage from './components/GardenPage'
import GardenMapPage from './components/GardenMapPage'
import DashboardPage from './components/DashboardPage'
import './App.css'

type Page = 'dashboard' | 'garden' | 'garden-map' | 'settings'
type AuthView = 'login' | 'register'

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [authChecking, setAuthChecking] = useState(true)
  const [page, setPage] = useState<Page>('dashboard')
  const [authView, setAuthView] = useState<AuthView>('login')
  const [registered, setRegistered] = useState<{ username: string } | null>(null)

  useEffect(() => {
    getMe()
      .then(setUser)
      .catch(() => {})
      .finally(() => setAuthChecking(false))
  }, [])

  function handleLogin(loggedInUser: User) {
    setUser(loggedInUser)
    setPage('dashboard')
    setRegistered(null)
  }

  async function handleLogout() {
    try {
      await logout()
    } finally {
      setUser(null)
      setAuthView('login')
    }
  }

  function handleRegistered(username: string) {
    setRegistered({ username })
    setAuthView('login')
  }

  if (authChecking) {
    return (
      <div className="page-center">
        <div className="card" style={{ textAlign: 'center' }}>
          Loading…
        </div>
      </div>
    )
  }

  if (!user) {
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

  if (page === 'garden-map') {
    return <GardenMapPage onLogout={handleLogout} onNavigate={setPage} />
  }

  return <DashboardPage onLogout={handleLogout} onNavigate={setPage} />
}
