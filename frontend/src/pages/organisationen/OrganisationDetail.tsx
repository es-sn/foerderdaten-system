import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchOrganisation, fetchOrganisationHistory } from '../../api/organisationen'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { StatusBadge } from '../../components/ui/StatusBadge'
import type { AnfrageStatus } from '../../types'

const RECHTSFORM_LABELS: Record<string, string> = {
  e_v: 'e.V.', ggmbh: 'gGmbH', gug: 'gUG', stiftung: 'Stiftung',
  informell: 'Informell', sonstige: 'Sonstige',
}

interface HistoryAnfrage {
  id: string
  status: string
  anliegen_freitext: string
  created_at: string
}

interface History {
  anfragen: HistoryAnfrage[]
}

export function OrganisationDetail() {
  const { id } = useParams<{ id: string }>()

  const { data: org, isLoading, isError } = useQuery({
    queryKey: ['organisation', id],
    queryFn: () => fetchOrganisation(id!),
    enabled: !!id,
  })

  const { data: history } = useQuery({
    queryKey: ['organisation-history', id],
    queryFn: () => fetchOrganisationHistory(id!) as Promise<History>,
    enabled: !!id,
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !org) return (
    <div className="p-6 text-sm text-red-600">Organisation nicht gefunden.</div>
  )

  return (
    <div className="p-6 max-w-3xl">
      {/* Breadcrumb */}
      <div className="mb-4 text-sm text-gray-500">
        <Link to="/organisationen" className="hover:underline">Organisationen</Link>
        <span className="mx-2">›</span>
        <span>{org.name}</span>
      </div>

      <div className="space-y-4">
        {/* Stammdaten */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <div className="mb-4 flex items-start justify-between">
            <div>
              <h2 className="text-lg font-semibold text-gray-900">{org.name}</h2>
              <p className="text-sm text-gray-500">
                {RECHTSFORM_LABELS[org.rechtsform] ?? org.rechtsform} · {org.region}
              </p>
            </div>
            <div className="flex gap-2">
              <Link
                to={`/organisationen/${id}/bearbeiten`}
                className="rounded-md border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50"
              >
                Bearbeiten
              </Link>
              <Link
                to={`/anfragen/neu?organisations_id=${id}`}
                className="rounded-md bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700"
              >
                + Neue Anfrage
              </Link>
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-3 text-sm">
            {org.kurzbeschreibung && (
              <div className="col-span-2">
                <dt className="text-gray-500">Kurzbeschreibung</dt>
                <dd className="mt-0.5 text-gray-800">{org.kurzbeschreibung}</dd>
              </div>
            )}
            {org.website && (
              <div>
                <dt className="text-gray-500">Website</dt>
                <dd>
                  <a href={org.website} target="_blank" rel="noreferrer"
                    className="text-blue-600 hover:underline truncate block max-w-xs">
                    {org.website}
                  </a>
                </dd>
              </div>
            )}
            {org.gruendungsjahr && (
              <div>
                <dt className="text-gray-500">Gründungsjahr</dt>
                <dd>{org.gruendungsjahr}</dd>
              </div>
            )}
            {org.vereinsregister_nr && (
              <div>
                <dt className="text-gray-500">Vereinsregisternummer</dt>
                <dd>{org.vereinsregister_nr}</dd>
              </div>
            )}
            {org.themenfelder.length > 0 && (
              <div className="col-span-2">
                <dt className="text-gray-500">Themenfelder</dt>
                <dd className="mt-1 flex flex-wrap gap-1">
                  {org.themenfelder.map((t) => (
                    <span key={t} className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-700">{t}</span>
                  ))}
                </dd>
              </div>
            )}
            {org.zielgruppen && org.zielgruppen.length > 0 && (
              <div className="col-span-2">
                <dt className="text-gray-500">Zielgruppen</dt>
                <dd className="mt-1 flex flex-wrap gap-1">
                  {org.zielgruppen.map((z) => (
                    <span key={z} className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-700">{z}</span>
                  ))}
                </dd>
              </div>
            )}
          </dl>
        </div>

        {/* Anfragen-Historie */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <h3 className="mb-3 text-base font-semibold text-gray-900">
            Anfragen ({history?.anfragen.length ?? 0})
          </h3>
          {!history || history.anfragen.length === 0 ? (
            <p className="text-sm text-gray-400 italic">Noch keine Anfragen für diese Organisation.</p>
          ) : (
            <div className="space-y-2">
              {history.anfragen.map((a) => (
                <div key={a.id} className="flex items-center justify-between rounded-md border border-gray-100 px-3 py-2">
                  <div className="min-w-0">
                    <Link to={`/anfragen/${a.id}`} className="text-sm font-medium text-blue-600 hover:underline">
                      {a.anliegen_freitext.length > 70
                        ? a.anliegen_freitext.slice(0, 70) + '…'
                        : a.anliegen_freitext}
                    </Link>
                    <p className="text-xs text-gray-400">
                      {new Date(a.created_at).toLocaleDateString('de-DE')}
                    </p>
                  </div>
                  <StatusBadge status={a.status as AnfrageStatus} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}