import { NavLink, Outlet, useOutletContext, useParams, Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchAnfrage } from '../../api/anfragen'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import type { Anfrage, AnfrageStatus } from '../../types'

// Fall-Workspace (F-02): Die Anfrage ist der zentrale Container. Die sieben
// Prozessschritte der Beratung werden Tabs innerhalb dieser Seite — statt
// über die Sidebar auf getrennte Tabellen-Listen verteilt.

// Die einmal geladene Anfrage wird per Outlet-Context an die Tabs durchgereicht,
// damit nicht jeder Tab neu lädt. Vergleich Java: wie ein request-scoped Bean,
// das die Kind-Views gemeinsam nutzen.
type FallContext = { anfrage: Anfrage }

export function useFall(): FallContext {
  return useOutletContext<FallContext>()
}

const TABS = [
  { to: '',              label: 'Überblick',    icon: '📋', end: true },
  { to: 'organisation',  label: 'Organisation', icon: '🏢', end: false },
  { to: 'idee',          label: 'Idee',         icon: '✨', end: false },
  { to: 'suchprofil',    label: 'Suchprofil',   icon: '🔍', end: false },
  { to: 'matching',      label: 'Matching',     icon: '🎯', end: false },
  { to: 'eignung',       label: 'Eignung',      icon: '✓',  end: false },
]

export function AnfrageWorkspace() {
  const { id } = useParams<{ id: string }>()

  const { data: anfrage, isLoading, isError } = useQuery({
    queryKey: ['anfrage', id],
    queryFn: () => fetchAnfrage(id!),
    enabled: !!id,
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !anfrage) {
    return <div className="p-6 text-sm text-red-600">Anfrage nicht gefunden.</div>
  }

  const titel =
    anfrage.anliegen_freitext.length > 90
      ? anfrage.anliegen_freitext.slice(0, 90) + '…'
      : anfrage.anliegen_freitext

  return (
    <div className="flex h-full flex-col">
      {/* Fall-Kopf */}
      <div className="border-b border-gray-200 bg-white px-6 pt-4">
        <div className="mb-3 flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="text-sm text-gray-500">
              <Link to="/anfragen" className="hover:underline">Meine Anfragen</Link>
              <span className="mx-2">›</span>
              <span>Fall</span>
            </div>
            <div className="mt-1 flex items-center gap-3">
              <StatusBadge status={anfrage.status as AnfrageStatus} />
              <h1 className="truncate text-base font-semibold text-gray-900">{titel}</h1>
            </div>
          </div>
          <Link
            to={`/anfragen/${id}/bearbeiten`}
            className="shrink-0 rounded-md border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50"
          >
            Bearbeiten
          </Link>
        </div>

        {/* Tab-Leiste in Prozessreihenfolge */}
        <nav className="-mb-px flex gap-1 overflow-x-auto">
          {TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to === '' ? `/anfragen/${id}` : `/anfragen/${id}/${tab.to}`}
              end={tab.end}
              className={({ isActive }) =>
                `flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? 'border-blue-600 text-blue-700'
                    : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-800'
                }`
              }
            >
              <span>{tab.icon}</span>
              {tab.label}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* Aktiver Tab */}
      <div className="flex-1 overflow-y-auto p-6">
        <Outlet context={{ anfrage } satisfies FallContext} />
      </div>
    </div>
  )
}
