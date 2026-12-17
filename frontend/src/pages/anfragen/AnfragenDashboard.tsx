import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchAnfragen } from '../../api/anfragen'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import type { AnfrageStatus } from '../../types'

const STATUS_OPTIONEN: { value: string; label: string }[] = [
  { value: '',               label: 'Alle' },
  { value: 'neu',            label: 'Neu' },
  { value: 'in_bearbeitung', label: 'In Bearbeitung' },
  { value: 'wartend',        label: 'Wartend' },
  { value: 'abgeschlossen',  label: 'Abgeschlossen' },
]

export function AnfragenDashboard() {
  // Startfilter aus der URL (?status=…) übernehmen — so filtern die Dashboard-Kacheln vor.
  const [searchParams] = useSearchParams()
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') ?? '')

  const { data, isLoading, isError } = useQuery({
    queryKey: ['anfragen', statusFilter],
    queryFn: () => fetchAnfragen({ status: statusFilter || undefined }),
  })

  return (
    <div className="p-6">
      {/* Header */}
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">Meine Anfragen</h2>
          <p className="text-sm text-gray-500">{data?.total ?? 0} Einträge gesamt</p>
        </div>
        <Link
          to="/anfragen/neu"
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          + Neue Anfrage
        </Link>
      </div>

      {/* Statusfilter */}
      <div className="mb-4 flex gap-2">
        {STATUS_OPTIONEN.map((opt) => (
          <button
            key={opt.value}
            onClick={() => setStatusFilter(opt.value)}
            className={`rounded-full px-3 py-1 text-sm font-medium transition-colors ${
              statusFilter === opt.value
                ? 'bg-blue-600 text-white'
                : 'bg-white text-gray-600 border border-gray-200 hover:bg-gray-50'
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {/* Inhalt */}
      {isLoading && <LoadingSpinner />}

      {isError && (
        <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
          Fehler beim Laden der Anfragen.
        </div>
      )}

      {data && data.items.length === 0 && (
        <div className="rounded-md border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
          Keine Anfragen vorhanden.
        </div>
      )}

      {data && data.items.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Status</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Anliegen</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Erstellt</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Betrag</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {data.items.map((anfrage) => (
                <tr key={anfrage.id} className="hover:bg-gray-50">
                  <td className="px-4 py-3">
                    <StatusBadge status={anfrage.status as AnfrageStatus} />
                  </td>
                  <td className="px-4 py-3">
                    <Link
                      to={`/anfragen/${anfrage.id}`}
                      className="text-sm font-medium text-blue-600 hover:underline"
                    >
                      {anfrage.anliegen_freitext.length > 80
                        ? anfrage.anliegen_freitext.slice(0, 80) + '…'
                        : anfrage.anliegen_freitext}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-500">
                    {new Date(anfrage.created_at).toLocaleDateString('de-DE')}
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-500">
                    {anfrage.gewuenschter_betrag
                      ? `${Number(anfrage.gewuenschter_betrag).toLocaleString('de-DE')} €`
                      : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}