import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchSuchprofile } from '../../api/suchprofile'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'

export function SuchprofileListe() {
  const { data: suchprofile = [], isLoading, isError } = useQuery({
    queryKey: ['suchprofile'],
    queryFn: () => fetchSuchprofile(),
  })

  return (
    <div className="p-6">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">Suchprofile</h2>
          <p className="text-sm text-gray-500">{suchprofile.length} Einträge</p>
        </div>
        <Link
          to="/suchprofile/neu"
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          + Suchprofil anlegen
        </Link>
      </div>

      {isLoading && <LoadingSpinner />}

      {isError && (
        <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
          Fehler beim Laden der Suchprofile.
        </div>
      )}

      {!isLoading && suchprofile.length === 0 && (
        <div className="rounded-md border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
          Noch keine Suchprofile vorhanden.
        </div>
      )}

      {suchprofile.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Themenfelder</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Region</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Betrag</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Alert</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Angelegt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {suchprofile.map((profil) => (
                <tr key={profil.id} className="hover:bg-gray-50">
                  <td className="px-4 py-3">
                    <Link
                      to={`/suchprofile/${profil.id}`}
                      className="text-sm font-medium text-blue-600 hover:underline"
                    >
                      {profil.themenfelder.length > 0
                        ? profil.themenfelder.join(', ')
                        : '—'}
                    </Link>
                    {profil.freitext_beschreibung && (
                      <p className="mt-0.5 text-xs text-gray-400 truncate max-w-xs">
                        {profil.freitext_beschreibung}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-600">
                    {profil.region ?? '—'}
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-600">
                    {profil.betrag_min || profil.betrag_max
                      ? `${profil.betrag_min ? Number(profil.betrag_min).toLocaleString('de-DE') + ' €' : '?'} – ${profil.betrag_max ? Number(profil.betrag_max).toLocaleString('de-DE') + ' €' : '?'}`
                      : '—'}
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${
                      profil.alert_aktiv
                        ? 'bg-green-100 text-green-700'
                        : 'bg-gray-100 text-gray-500'
                    }`}>
                      {profil.alert_aktiv ? '✓ Aktiv' : 'Inaktiv'}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-500">
                    {new Date(profil.created_at).toLocaleDateString('de-DE')}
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