import { useNavigate } from 'react-router-dom'
import { getSettings } from '../api/settings'
import { useAsync } from '../hooks/useAsync'
import SettingsForm from './SettingsForm'

interface Props {
  onLogout: () => void
}

export default function SettingsPage({ onLogout }: Props) {
  const navigate = useNavigate()
  // Loaded once; the form keeps its own state after that (see SettingsForm).
  const { data, error } = useAsync(getSettings, [])

  if (data === undefined && error === null) {
    return <div className="page-center"><p>Loading…</p></div>
  }

  return (
    <div className="page">
      <header className="topbar">
        <span className="topbar-title">🌱 Garden Dashboard</span>
        <nav style={{ display: 'flex', gap: '.5rem', alignItems: 'center' }}>
          <button className="btn-ghost" onClick={() => navigate('/')}>Dashboard</button>
          <button className="btn-ghost" onClick={() => navigate('/garden')}>Garden</button>
          <button className="btn-ghost" onClick={() => navigate('/garden-map')}>Garden Map</button>
          <button className="btn-ghost" onClick={onLogout}>Sign out</button>
        </nav>
      </header>

      <main className="content">
        <h1>Account Settings</h1>
        {data === undefined ? (
          // The load failed: no form, so nothing can save default values over
          // the user's real settings. Fixed wording: useAsync's text is ignored.
          <p className="msg msg-error" role="alert">Could not load settings. Please try again.</p>
        ) : (
          <>
            <p className="hint">Signed in as <strong>{data.username}</strong></p>
            <SettingsForm initial={data} />
          </>
        )}
      </main>
    </div>
  )
}
