import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchOrganisationen } from '../../api/organisationen'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'

const RECHTSFORM_LABELS: Record<string, string> = {
  e_v: 'e.V.', ggmbh: 'gGmbH', gug: 'gUG', stiftung: 'Stiftung',
  informell: 'Informell', sonstige: 'Sonstige',
}

export function OrganisationenListe() {
  const { data: organisationen = [], isLoading, isError } = useQuery({
    queryKey: ['organisationen'],
    queryFn: () => fetchOrganisationen(),
  })

  return (
    <div className="p-6">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">Organisationen</h2>
          <p className="text-sm text-gray-500">{organisationen.length} Einträge</p>
        </div>
        <Link
          to="/organisationen/neu"
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          + Organisation anlegen
        </Link>
      </div>

      {isLoading && <LoadingSpinner />}

      {isError && (
        <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
          Fehler beim Laden der Organisationen.
        </div>
      )}

      {!isLoading && organisationen.length === 0 && (
        <div className="rounded-md border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
          Noch keine Organisationen vorhanden. Lege die erste Organisation an.
        </div>
      )}

      {organisationen.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Name</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Rechtsform</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Region</th>
                <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">Angelegt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {organisationen.map((org) => (
                <tr key={org.id} className="hover:bg-gray-50">
                  <td className="px-4 py-3">
                    <Link
                      to={`/organisationen/${org.id}`}
                      className="text-sm font-medium text-blue-600 hover:underline"
                    >
                      {org.name}
                    </Link>
                    {org.kurzbeschreibung && (
                      <p className="mt-0.5 text-xs text-gray-400 truncate max-w-xs">
                        {org.kurzbeschreibung}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-600">
                    {RECHTSFORM_LABELS[org.rechtsform] ?? org.rechtsform}
                  </td>
                  <td className="px-4 py-3 text-sm text-gray-600">{org.region}</td>
                  <td className="px-4 py-3 text-sm text-gray-500">
                    {new Date(org.created_at).toLocaleDateString('de-DE')}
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