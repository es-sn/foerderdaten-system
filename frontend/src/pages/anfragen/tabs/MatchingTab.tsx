import { Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { fetchSuchprofile } from '../../../api/suchprofile'
import { fetchMerkliste, removeFromMerkliste } from '../../../api/merkliste'
import { LoadingSpinner } from '../../../components/ui/LoadingSpinner'
import { useFall } from '../AnfrageWorkspace'

export function MatchingTab() {
  const { anfrage } = useFall()
  const queryClient = useQueryClient()

  const { data: suchprofile = [], isLoading } = useQuery({
    queryKey: ['suchprofile', { anfrage_id: anfrage.id }],
    queryFn: () => fetchSuchprofile({ anfrage_id: anfrage.id }),
  })

  const { data: merkliste = [] } = useQuery({
    queryKey: ['merkliste', anfrage.id],
    queryFn: () => fetchMerkliste(anfrage.id),
  })

  const removeMerkliste = useMutation({
    mutationFn: (eintrag_id: string) => removeFromMerkliste(eintrag_id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['merkliste', anfrage.id] }),
  })

  return (
    <div className="grid max-w-4xl gap-6 lg:grid-cols-2">
      {/* Matching starten */}
      <div>
        <h2 className="mb-1 text-base font-semibold text-gray-900">Fördermittel finden</h2>
        <p className="mb-3 text-sm text-gray-500">
          Das Matching läuft aus einem Suchprofil heraus (4 Stufen: Filter, Tags, Vektorsuche, KI-Ranking).
        </p>

        {isLoading && <LoadingSpinner />}

        {!isLoading && suchprofile.length === 0 && (
          <div className="rounded-md border border-dashed border-gray-300 p-6 text-center text-sm text-gray-500">
            Noch kein Suchprofil. Lege im Tab „Suchprofil" eines an, um das Matching zu starten.
          </div>
        )}

        <div className="space-y-2">
          {suchprofile.map((profil) => (
            <div key={profil.id} className="rounded-lg border border-gray-200 bg-white p-4">
              <p className="mb-2 text-sm font-medium text-gray-900">
                {profil.titel || (profil.themenfelder.length > 0 ? profil.themenfelder.join(', ') : '— ohne Themenfeld —')}
              </p>
              <Link
                to={`/matching?suchprofil_id=${profil.id}`}
                className="inline-block rounded-md bg-green-600 px-3 py-2 text-sm font-medium text-white hover:bg-green-700"
              >
                🎯 Matching starten
              </Link>
            </div>
          ))}
        </div>
      </div>

      {/* Merkliste des Falls */}
      <div>
        <h2 className="mb-3 text-base font-semibold text-gray-900">
          Gemerkte Programme
          <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-700">
            {merkliste.length}
          </span>
        </h2>
        {merkliste.length === 0 ? (
          <p className="text-sm italic text-gray-400">
            Noch nichts gemerkt. In der Trefferliste per „Merken" ablegen.
          </p>
        ) : (
          <div className="space-y-2">
            {merkliste.map((eintrag) => (
              <div key={eintrag.id} className="flex items-start justify-between rounded-md border border-gray-100 bg-white px-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-gray-800">
                    {eintrag.foerderprogramm_name ?? '(Programm nicht gefunden)'}
                  </p>
                  {eintrag.notiz && <p className="mt-0.5 text-xs text-gray-600">{eintrag.notiz}</p>}
                  <p className="mt-0.5 text-xs text-gray-400">
                    Gemerkt am {new Date(eintrag.created_at).toLocaleDateString('de-DE')}
                  </p>
                </div>
                <button
                  onClick={() => removeMerkliste.mutate(eintrag.id)}
                  disabled={removeMerkliste.isPending}
                  className="ml-3 shrink-0 text-xs text-red-400 hover:text-red-600 disabled:opacity-50"
                  title="Von Merkliste entfernen"
                >
                  ✕
                </button>
              </div>
            ))}
          </div>
        )}
        {merkliste.length > 0 && (
          <Link
            to={`/anfragen/${anfrage.id}/eignung`}
            className="mt-4 block w-full rounded-md border border-green-600 px-3 py-2 text-center text-sm font-medium text-green-700 hover:bg-green-50"
          >
            ✓ Zur Eignungsprüfung ({merkliste.length} Programme)
          </Link>
        )}
      </div>
    </div>
  )
}
