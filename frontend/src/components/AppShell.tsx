import { NavLink, Outlet } from 'react-router-dom'
import LeafIcon from './LeafIcon'

interface Props {
  onLogout: () => void
}

interface NavItem {
  to: string
  label: string
  /** Path data for a 24x24 stroke icon. */
  icon: string
  /** Match the path exactly (only "/" needs this). */
  end?: boolean
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Today', icon: 'M4 6h2M4 12h2M4 18h2M9 6h11M9 12h11M9 18h11', end: true },
  { to: '/garden', label: 'Garden', icon: 'M5 19c0-8 5-13 14-14 0 9-5 14-14 14zM5 19l7-7' },
  { to: '/garden-map', label: 'Map', icon: 'M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14' },
  { to: '/settings', label: 'Settings', icon: 'M4 7h10M18 7h2M4 17h2M10 17h10M14 5v4M6 15v4' },
]

/**
 * Layout for the signed-in pages: a header with the app title, the main nav
 * (top bar on wide screens, bottom tab bar on phones: same markup, CSS decides)
 * and Sign out, then the current page inside <main>.
 */
export default function AppShell({ onLogout }: Props) {
  return (
    <div className="app-shell">
      <header className="app-header">
        <span className="app-title">
          <LeafIcon />
          Garden Dashboard
        </span>
        <nav aria-label="Main" className="app-nav">
          {NAV_ITEMS.map(item => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => (isActive ? 'app-nav-link is-active' : 'app-nav-link')}
            >
              <svg
                className="app-nav-icon"
                viewBox="0 0 24 24"
                width="24"
                height="24"
                fill="none"
                stroke="currentColor"
                strokeWidth={1.8}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d={item.icon} />
              </svg>
              <span className="app-nav-label">{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <button type="button" className="btn-ghost app-signout" onClick={onLogout}>
          Sign out
        </button>
      </header>
      <main className="app-main">
        <Outlet />
      </main>
    </div>
  )
}
