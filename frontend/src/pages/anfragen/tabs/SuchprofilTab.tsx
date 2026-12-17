import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchSuchprofile } from '../../../api/suchprofile'
import { LoadingSpinner } from '../../../components/ui/LoadingSpinner'
import { useFall } from '../AnfrageWorkspace'

export function SuchprofilTab() {
  const { anfrage } = useFall()

  const { data: suchprofile = [], isLoading, isError } = useQuery({
    queryKey: ['suchprofile', { anfrage_id: anfrage.id }],
    queryFn: () => fetchSuchprofile({ anfrage_id: anfrage.id }),
  })

  return (
    <div className="max-w-3xl">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-gray-900">Suchprofile</h2>
          <p className="text-sm text-gray-500">
            Übersetzt „Verein + Projektidee" in Suchparameter. Ein Fall kann mehrere Suchprofile haben.
          </p>
        </div>
        <Link
          to={`/suchprofile/neu?anfrage_id=${anfrage.id}`}
          className="shrink-0 rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white hover:bg-green-700"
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
          Noch kein Suchprofil für diesen Fall. Über „✨ KI-Suchprofil ableiten" im Formular lässt sich
          aus Anfrage + Organisation ein Entwurf erzeugen.
        </div>
      )}

      {suchprofile.length > 0 && (
        <div className="space-y-2">
          {suchprofile.map((profil) => (
            <Link
              key={profil.id}
              to={`/suchprofile/${profil.id}`}
              className="block rounded-lg border border-gray-200 bg-white p-4 hover:border-blue-300 hover:bg-blue-50/40"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-gray-900">
                    {profil.titel || (profil.themenfelder.length > 0 ? profil.themenfelder.join(', ') : '— ohne Themenfeld —')}
                  </p>
                  {profil.titel && profil.themenfelder.length > 0 && (
                    <p className="mt-0.5 text-xs text-gray-500">{profil.themenfelder.join(', ')}</p>
                  )}
                  {profil.freitext_beschreibung && (
                    <p className="mt-0.5 truncate text-xs text-gray-500">{profil.freitext_beschreibung}</p>
                  )}
                  <p className="mt-1 text-xs text-gray-400">
                    {profil.region ?? 'ohne Region'}
                    {(profil.betrag_min || profil.betrag_max) && (
                      <> · {profil.betrag_min ? Number(profil.betrag_min).toLocaleString('de-DE') + ' €' : '?'} – {profil.betrag_max ? Number(profil.betrag_max).toLocaleString('de-DE') + ' €' : '?'}</>
                    )}
                  </p>
                </div>
                <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${
                  profil.alert_aktiv ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-500'
                }`}>
                  {profil.alert_aktiv ? '✓ Alert' : 'Alert aus'}
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
