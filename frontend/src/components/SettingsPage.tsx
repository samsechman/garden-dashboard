import { getSettings } from '../api/settings'
import { useAsync } from '../hooks/useAsync'
import SettingsForm from './SettingsForm'

export default function SettingsPage() {
  // Loaded once; the form keeps its own state after that (see SettingsForm).
  const { data, error } = useAsync(getSettings, [])

  if (data === undefined && error === null) {
    return <div className="page-center"><p>Loading…</p></div>
  }

  return (
    <div className="content">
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
    </div>
  )
}
