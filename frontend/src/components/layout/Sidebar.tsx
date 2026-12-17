import { NavLink } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'

// F-02: prozessorientierte Navigation. Der Beratungsablauf läuft entlang einer
// Anfrage (Fall-Workspace) — die früheren Menüpunkte je Tabelle (Projektideen,
// Suchprofile) sind jetzt Tabs innerhalb des Falls. Bleiben als Gruppen:
// „Arbeitsbereich" (Einstieg + Fälle) und „Nachschlagen" (Stammdaten/Katalog).
const NAV_GRUPPEN = [
  {
    titel: 'Arbeitsbereich',
    items: [
      { to: '/',               label: 'Dashboard',      icon: '🏠', end: true },
      { to: '/anfragen',       label: 'Meine Anfragen', icon: '📋', end: false },
    ],
  },
  {
    titel: 'Nachschlagen',
    items: [
      { to: '/organisationen',  label: 'Organisationen',  icon: '🏢', end: false },
      { to: '/foerderprogramme', label: 'Förderprogramme', icon: '💶', end: false },
    ],
  },
]

export function Sidebar() {
  const { user, logout } = useAuth()

  return (
    <aside className="flex h-screen w-56 flex-col border-r border-gray-200 bg-white">
      {/* Logo / Titel */}
      <div className="border-b border-gray-200 px-4 py-4">
        <h1 className="text-sm font-semibold text-gray-900">Förderdaten-System</h1>
        <p className="text-xs text-gray-500">Interne Beratung</p>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-4 overflow-y-auto px-2 py-3">
        {NAV_GRUPPEN.map((gruppe) => (
          <div key={gruppe.titel}>
            <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wide text-gray-400">
              {gruppe.titel}
            </p>
            {gruppe.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-blue-50 text-blue-700'
                      : 'text-gray-600 hover:bg-gray-50 hover:text-gray-900'
                  }`
                }
              >
                <span>{item.icon}</span>
                {item.label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      {/* Benutzer + Logout */}
      <div className="border-t border-gray-200 px-4 py-3">
        <p className="truncate text-xs text-gray-500">{user?.email}</p>
        <button
          onClick={logout}
          className="mt-1 text-xs text-gray-400 hover:text-gray-600"
        >
          Abmelden
        </button>
      </div>
    </aside>
  )
}