import { useState, useEffect } from 'react'
import { Routes, Route, Navigate, useNavigate } from 'react-router-dom'
import { type User, logout, getMe } from './api/auth'
import LoginPage from './components/LoginPage'
import RegisterPage from './components/RegisterPage'
import SettingsPage from './components/SettingsPage'
import GardenPage from './components/GardenPage'
import GardenMapPage from './components/GardenMapPage'
import DashboardPage from './components/DashboardPage'
import AppShell from './components/AppShell'
import './App.css'

type AuthView = 'login' | 'register'

export default function App() {
  const navigate = useNavigate()
  const [user, setUser] = useState<User | null>(null)
  const [authChecking, setAuthChecking] = useState(true)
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
    // Always land on the dashboard after login, whatever URL was left behind
    // (e.g. the page the user was on when they logged out).
    navigate('/', { replace: true })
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

  return (
    <Routes>
      <Route element={<AppShell onLogout={handleLogout} />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/garden" element={<GardenPage />} />
        <Route path="/garden-map" element={<GardenMapPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
