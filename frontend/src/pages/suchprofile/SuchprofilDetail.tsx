import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { fetchSuchprofil, deleteSuchprofil } from '../../api/suchprofile'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { ANTRAGSTELLER_TYP_OPTIONEN } from '../../constants/taxonomie'
import apiClient from '../../api/client'

const ANTRAGSTELLER_TYP_LABEL: Record<string, string> = Object.fromEntries(
  ANTRAGSTELLER_TYP_OPTIONEN.map((o) => [o.wert, o.label]),
)

export function SuchprofilDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [confirmDelete, setConfirmDelete] = useState(false)

  const { data: profil, isLoading, isError } = useQuery({
    queryKey: ['suchprofil', id],
    queryFn: () => fetchSuchprofil(id!),
    enabled: !!id,
  })

  const deleteMutation = useMutation({
    mutationFn: () => deleteSuchprofil(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['suchprofile'] })
      // Zurück zur Anfrage wenn verknüpft, sonst zur Liste
      navigate(profil?.anfrage_id ? `/anfragen/${profil.anfrage_id}` : '/suchprofile')
    },
  })


  const toggleAlertMutation = useMutation({
    mutationFn: () =>
      apiClient.patch(`/suchprofile/${id}`, { alert_aktiv: !profil?.alert_aktiv }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['suchprofil', id] })
      queryClient.invalidateQueries({ queryKey: ['suchprofile'] })
    },
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !profil) return (
    <div className="p-6 text-sm text-red-600">Suchprofil nicht gefunden.</div>
  )

  return (
    <div className="p-6 max-w-2xl">
      {/* Breadcrumb — bei anfrage-gebundenem Profil zurück zum Fall, sonst zur globalen Liste */}
      <div className="mb-4 text-sm text-gray-500">
        {profil.anfrage_id ? (
          <Link to={`/anfragen/${profil.anfrage_id}/suchprofil`} className="hover:underline">← Zurück zum Fall</Link>
        ) : (
          <Link to="/suchprofile" className="hover:underline">Suchprofile</Link>
        )}
        <span className="mx-2">›</span>
        <span>{profil.titel || profil.themenfelder.join(', ') || 'Detail'}</span>
      </div>

      <h1 className="mb-4 text-xl font-semibold text-gray-900">
        {profil.titel || profil.themenfelder.join(', ') || 'Suchprofil'}
      </h1>

      <div className="space-y-4">
        {/* Suchparameter */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold text-gray-900">Suchparameter</h2>
            <div className="flex gap-2">
              <button
                onClick={() => toggleAlertMutation.mutate()}
                disabled={toggleAlertMutation.isPending}
                className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                  profil.alert_aktiv
                    ? 'bg-green-100 text-green-700 hover:bg-green-200'
                    : 'bg-gray-100 text-gray-500 hover:bg-gray-200'
                }`}
              >
                {profil.alert_aktiv ? '✓ Alert aktiv' : 'Alert inaktiv'}
              </button>
              <button
                onClick={() => navigate(`/suchprofile/${id}/bearbeiten`)}
                className="rounded-md border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50"
              >
                Bearbeiten
              </button>
              <button
                onClick={() => navigate(`/matching?suchprofil_id=${profil.id}`)}
                className="rounded-md bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700"
              >
                Matching starten →
              </button>
              {confirmDelete ? (
                <span className="flex items-center gap-1.5">
                  <span className="text-xs text-red-600">Wirklich löschen?</span>
                  <button
                    onClick={() => deleteMutation.mutate()}
                    disabled={deleteMutation.isPending}
                    className="rounded-md bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-50"
                  >
                    {deleteMutation.isPending ? '…' : 'Ja'}
                  </button>
                  <button
                    onClick={() => setConfirmDelete(false)}
                    className="rounded-md border border-gray-300 px-2.5 py-1 text-xs text-gray-600 hover:bg-gray-50"
                  >
                    Abbrechen
                  </button>
                </span>
              ) : (
                <button
                  onClick={() => setConfirmDelete(true)}
                  className="rounded-md border border-red-200 px-3 py-1.5 text-sm font-medium text-red-600 hover:bg-red-50"
                >
                  Löschen
                </button>
              )}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-4 text-sm">
            <div className="col-span-2">
              <dt className="text-gray-500">Antragsteller-Typ</dt>
              <dd className="font-medium">
                {ANTRAGSTELLER_TYP_LABEL[profil.antragsteller_typ] ?? profil.antragsteller_typ}
              </dd>
            </div>

            <div className="col-span-2">
              <dt className="text-gray-500">Themenfelder</dt>
              <dd className="mt-1 flex flex-wrap gap-1">
                {profil.themenfelder.map((t) => (
                  <span key={t} className="rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700">
                    {t}
                  </span>
                ))}
              </dd>
            </div>

            {profil.foerderarten && profil.foerderarten.length > 0 && (
              <div className="col-span-2">
                <dt className="text-gray-500">Förderarten</dt>
                <dd className="mt-1 flex flex-wrap gap-1">
                  {profil.foerderarten.map((f) => (
                    <span key={f} className="rounded-full bg-green-50 px-2.5 py-0.5 text-xs font-medium text-green-700">
                      {f}
                    </span>
                  ))}
                </dd>
              </div>
            )}

            {profil.region && (
              <div>
                <dt className="text-gray-500">Region</dt>
                <dd className="font-medium">{profil.region}</dd>
              </div>
            )}

            {profil.projektphase && (
              <div>
                <dt className="text-gray-500">Projektphase</dt>
                <dd className="font-medium">{profil.projektphase}</dd>
              </div>
            )}

            {(profil.betrag_min || profil.betrag_max) && (
              <div>
                <dt className="text-gray-500">Förderbetrag</dt>
                <dd className="font-medium">
                  {profil.betrag_min ? Number(profil.betrag_min).toLocaleString('de-DE') + ' €' : '—'}
                  {' bis '}
                  {profil.betrag_max ? Number(profil.betrag_max).toLocaleString('de-DE') + ' €' : 'offen'}
                </dd>
              </div>
            )}

            {profil.freitext_beschreibung && (
              <div className="col-span-2">
                <dt className="text-gray-500">Projektbeschreibung</dt>
                <dd className="mt-0.5 text-gray-700 whitespace-pre-wrap">{profil.freitext_beschreibung}</dd>
              </div>
            )}
          </dl>
        </div>

        {/* Verknüpfungen */}
        <div className="rounded-lg border border-gray-200 bg-white p-4 text-sm">
          <h3 className="mb-3 font-semibold text-gray-900">Verknüpfungen</h3>
          <dl className="space-y-2">
            {profil.anfrage_id && (
              <div className="flex justify-between">
                <dt className="text-gray-500">Anfrage</dt>
                <dd>
                  <Link to={`/anfragen/${profil.anfrage_id}`} className="text-blue-600 hover:underline">
                    Zur Anfrage →
                  </Link>
                </dd>
              </div>
            )}
            {profil.organisations_id && (
              <div className="flex justify-between">
                <dt className="text-gray-500">Organisation</dt>
                <dd>
                  <Link to={`/organisationen/${profil.organisations_id}`} className="text-blue-600 hover:underline">
                    Zum Profil →
                  </Link>
                </dd>
              </div>
            )}
            <div className="flex justify-between text-gray-400">
              <dt>Erstellt</dt>
              <dd>{new Date(profil.created_at).toLocaleDateString('de-DE')}</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  )
}