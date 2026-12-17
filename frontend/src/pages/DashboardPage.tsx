import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchAnfragen } from '../api/anfragen'
import { StatusBadge } from '../components/ui/StatusBadge'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import type { Anfrage, AnfrageStatus } from '../types'

// Dashboard (F-02, Cockpit): Einstieg statt Tabellen-Liste. Zeigt, wo Handlung
// nötig ist — Fallzahlen je Status + die offenen Fälle mit Direktsprung in den
// Fall-Workspace. Reine Frontend-Aggregation über die vorhandene Anfragen-API.

const KACHELN: { status: AnfrageStatus; label: string; farbe: string }[] = [
  { status: 'neu',            label: 'Neu',            farbe: 'border-blue-200 bg-blue-50 text-blue-700' },
  { status: 'in_bearbeitung', label: 'In Bearbeitung', farbe: 'border-amber-200 bg-amber-50 text-amber-700' },
  { status: 'wartend',        label: 'Wartend',        farbe: 'border-purple-200 bg-purple-50 text-purple-700' },
]

function kurz(text: string, max = 80): string {
  return text.length > max ? text.slice(0, max) + '…' : text
}

export function DashboardPage() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['anfragen', 'dashboard'],
    queryFn: () => fetchAnfragen({ limit: 200 }),
  })

  const items: Anfrage[] = data?.items ?? []
  const zaehle = (status: AnfrageStatus) => items.filter((a) => a.status === status).length
  const offeneFaelle = items.filter((a) => a.status !== 'abgeschlossen')

  return (
    <div className="p-6">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-gray-900">Dashboard</h1>
          <p className="text-sm text-gray-500">Überblick über deine laufenden Beratungsfälle</p>
        </div>
        <Link
          to="/anfragen/neu"
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          + Neue Anfrage
        </Link>
      </div>

      {isLoading && <LoadingSpinner />}
      {isError && (
        <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
          Fehler beim Laden der Anfragen.
        </div>
      )}

      {data && (
        <>
          {/* Status-Kacheln */}
          <div className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {KACHELN.map((k) => (
              <Link
                key={k.status}
                to={`/anfragen?status=${k.status}`}
                className={`rounded-lg border p-4 transition-shadow hover:shadow-sm ${k.farbe}`}
              >
                <p className="text-3xl font-bold">{zaehle(k.status)}</p>
                <p className="mt-1 text-sm font-medium">{k.label}</p>
              </Link>
            ))}
            <Link
              to="/anfragen"
              className="rounded-lg border border-gray-200 bg-white p-4 transition-shadow hover:shadow-sm"
            >
              <p className="text-3xl font-bold text-gray-900">{data.total}</p>
              <p className="mt-1 text-sm font-medium text-gray-600">Alle Anfragen</p>
            </Link>
          </div>

          {/* Offene Fälle */}
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-base font-semibold text-gray-900">Offene Fälle</h2>
            <Link to="/anfragen" className="text-sm text-blue-600 hover:underline">Alle anzeigen →</Link>
          </div>

          {offeneFaelle.length === 0 ? (
            <div className="rounded-md border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
              Keine offenen Fälle — alles abgearbeitet. 🎉
            </div>
          ) : (
            <div className="divide-y divide-gray-100 overflow-hidden rounded-lg border border-gray-200 bg-white">
              {offeneFaelle.map((a) => (
                <Link
                  key={a.id}
                  to={`/anfragen/${a.id}`}
                  className="flex items-center gap-3 px-4 py-3 hover:bg-gray-50"
                >
                  <StatusBadge status={a.status as AnfrageStatus} />
                  <span className="min-w-0 flex-1 truncate text-sm text-gray-800">
                    {kurz(a.anliegen_freitext)}
                  </span>
                  <span className="shrink-0 text-xs text-gray-400">
                    {new Date(a.created_at).toLocaleDateString('de-DE')}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
