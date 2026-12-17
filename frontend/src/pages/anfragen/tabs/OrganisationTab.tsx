import { Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { updateAnfrage } from '../../../api/anfragen'
import { fetchOrganisationen } from '../../../api/organisationen'
import { useFall } from '../AnfrageWorkspace'

export function OrganisationTab() {
  const { anfrage } = useFall()
  const queryClient = useQueryClient()

  const { data: organisationen = [] } = useQuery({
    queryKey: ['organisationen'],
    queryFn: () => fetchOrganisationen(),
  })

  const updateMutation = useMutation({
    mutationFn: (organisations_id: string | null) => updateAnfrage(anfrage.id, { organisations_id }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['anfrage', anfrage.id] })
      queryClient.invalidateQueries({ queryKey: ['anfragen'] })
    },
  })

  const verknuepfteOrg = organisationen.find((o) => o.id === anfrage.organisations_id)

  return (
    <div className="max-w-2xl">
      <div className="rounded-lg border border-gray-200 bg-white p-5">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-gray-900">Organisation</h2>
          <Link to="/organisationen/neu" className="text-sm text-blue-600 hover:underline">
            + Neu anlegen
          </Link>
        </div>

        <p className="mb-4 text-sm text-gray-500">
          Ein gutes Organisationsprofil ist die Grundlage für präzises Matching (Rechtsform, Region,
          Themenfelder). Es wird einmal angelegt und bei jeder Anfrage desselben Vereins wiederverwendet.
        </p>

        {verknuepfteOrg ? (
          <div className="mb-3 rounded-md border border-blue-100 bg-blue-50/60 px-4 py-3 text-sm">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="font-semibold text-blue-900">{verknuepfteOrg.name}</p>
                <p className="text-xs text-blue-600">
                  {verknuepfteOrg.rechtsform.replace('_', '.')} · {verknuepfteOrg.region}
                  {verknuepfteOrg.gruendungsjahr ? ` · gegr. ${verknuepfteOrg.gruendungsjahr}` : ''}
                </p>
              </div>
              <Link
                to={`/organisationen/${verknuepfteOrg.id}/bearbeiten`}
                className="shrink-0 text-xs text-blue-600 hover:underline"
              >
                ✎ Bearbeiten
              </Link>
            </div>

            {verknuepfteOrg.kurzbeschreibung && (
              <p className="mt-2 whitespace-pre-wrap text-gray-700">{verknuepfteOrg.kurzbeschreibung}</p>
            )}

            {verknuepfteOrg.themenfelder.length > 0 && (
              <div className="mt-3">
                <p className="mb-1 text-xs font-medium uppercase tracking-wide text-blue-500">Themenfelder</p>
                <div className="flex flex-wrap gap-1">
                  {verknuepfteOrg.themenfelder.map((t) => (
                    <span key={t} className="rounded-full border border-blue-100 bg-white px-2 py-0.5 text-xs text-blue-700">
                      {t}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {verknuepfteOrg.zielgruppen && verknuepfteOrg.zielgruppen.length > 0 && (
              <div className="mt-3">
                <p className="mb-1 text-xs font-medium uppercase tracking-wide text-blue-500">Zielgruppen</p>
                <p className="text-gray-700">{verknuepfteOrg.zielgruppen.join(', ')}</p>
              </div>
            )}

            {verknuepfteOrg.website && (
              <p className="mt-3 text-xs">
                <a href={verknuepfteOrg.website} target="_blank" rel="noreferrer" className="text-blue-600 hover:underline">
                  {verknuepfteOrg.website}
                </a>
              </p>
            )}
          </div>
        ) : (
          <p className="mb-3 text-sm italic text-gray-400">Noch keine Organisation verknüpft</p>
        )}

        <label className="mb-1 block text-xs font-medium text-gray-500">Verknüpfte Organisation</label>
        <select
          value={anfrage.organisations_id ?? ''}
          onChange={(e) => updateMutation.mutate(e.target.value || null)}
          disabled={updateMutation.isPending}
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none disabled:opacity-50"
        >
          <option value="">— Keine Organisation —</option>
          {organisationen.map((org) => (
            <option key={org.id} value={org.id}>
              {org.name} ({org.rechtsform.replace('_', '.')})
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}
