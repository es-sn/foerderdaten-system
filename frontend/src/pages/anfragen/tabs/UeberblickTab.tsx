import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { updateAnfrage, kiVorqualifizierung } from '../../../api/anfragen'
import { fetchOrganisation } from '../../../api/organisationen'
import { StatusBadge } from '../../../components/ui/StatusBadge'
import { ANTRAGSTELLER_TYP_OPTIONEN } from '../../../constants/taxonomie'
import type { AnfrageStatus } from '../../../types'
import { useFall } from '../AnfrageWorkspace'

const ANTRAGSTELLER_TYP_LABEL: Record<string, string> = Object.fromEntries(
  ANTRAGSTELLER_TYP_OPTIONEN.map((o) => [o.wert, o.label]),
)

const STATUS_OPTIONEN: AnfrageStatus[] = ['neu', 'in_bearbeitung', 'wartend', 'abgeschlossen']

// ki_einschaetzung ist unvalidiertes LLM-JSON: liefert das Modell statt eines Strings
// ein Objekt, wirft React "Objects are not valid as a React child" und die ganze
// Seite bleibt weiß. Darum jeden Freitextwert vor der Ausgabe zu Text zwingen.
function alsText(wert: unknown): string | null {
  if (typeof wert === 'string') return wert.trim() || null
  if (Array.isArray(wert)) return wert.filter((t) => typeof t === 'string').join(', ') || null
  if (wert && typeof wert === 'object') {
    const treffer = Object.values(wert).find((v) => typeof v === 'string' && v.trim())
    return (treffer as string | undefined) ?? null
  }
  return null
}

function alsTextListe(wert: unknown): string[] {
  if (!Array.isArray(wert)) return []
  return wert.map(alsText).filter((t): t is string => !!t)
}

export function UeberblickTab() {
  const { anfrage } = useFall()
  const queryClient = useQueryClient()
  const [notizen, setNotizen] = useState('')
  const [notizenGeaendert, setNotizenGeaendert] = useState(false)

  const { data: organisation } = useQuery({
    queryKey: ['organisation', anfrage.organisations_id],
    queryFn: () => fetchOrganisation(anfrage.organisations_id!),
    enabled: !!anfrage.organisations_id,
  })

  const vorqualifizierungMutation = useMutation({
    mutationFn: () => kiVorqualifizierung(anfrage.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['anfrage', anfrage.id] }),
  })

  const updateMutation = useMutation({
    mutationFn: (update: { status?: AnfrageStatus; notizen?: string }) =>
      updateAnfrage(anfrage.id, update),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['anfrage', anfrage.id] })
      queryClient.invalidateQueries({ queryKey: ['anfragen'] })
      setNotizenGeaendert(false)
    },
  })

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      {/* Hauptinhalt */}
      <div className="space-y-4 lg:col-span-2">
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-3">
            <StatusBadge status={anfrage.status as AnfrageStatus} />
            <span className="text-xs text-gray-400">
              Erstellt: {new Date(anfrage.created_at).toLocaleDateString('de-DE')}
            </span>
          </div>
          <h2 className="mb-2 text-base font-semibold text-gray-900">Anliegen</h2>
          <p className="whitespace-pre-wrap text-sm text-gray-700">{anfrage.anliegen_freitext}</p>
        </div>

        {/* KI-Vorqualifizierung */}
        <div className="rounded-lg border border-green-200 bg-white p-5">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-base font-semibold text-gray-900">KI-Vorqualifizierung</h2>
            <button
              onClick={() => vorqualifizierungMutation.mutate()}
              disabled={vorqualifizierungMutation.isPending}
              className="rounded-md bg-green-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-green-700 disabled:opacity-50"
            >
              {vorqualifizierungMutation.isPending
                ? 'KI analysiert…'
                : anfrage.ki_einschaetzung
                  ? '↻ Neu analysieren'
                  : '▶ KI-Analyse starten'}
            </button>
          </div>
          <p className="mb-3 text-xs text-gray-500">
            Ordnet das Anliegen fachlich vor ein — <span className="font-medium text-gray-600">wofür geht es eigentlich?</span>{' '}
            Die KI schlägt passende Themenfelder, Zielgruppe und Förderart vor und weist darauf hin,
            wenn die Anfrage anderswo besser aufgehoben wäre. Schnelle Orientierung, bevor Idee und Suchprofil folgen.
          </p>

          {vorqualifizierungMutation.isError && (
            <p className="mb-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-600">
              Analyse fehlgeschlagen — Ollama und Claude API nicht erreichbar.
            </p>
          )}

          {anfrage.ki_einschaetzung
            ? (() => {
                const ki = anfrage.ki_einschaetzung as Record<string, unknown>
                const themenfelder = alsTextListe(ki.themenfelder)
                const foerderart = alsTextListe(ki.foerderart)
                const zielgruppe = alsText(ki.zielgruppe)
                const weiterleitungshinweis = alsText(ki.weiterleitungshinweis)
                return (
                  <div className="space-y-3 text-sm">
                    {themenfelder.length ? (
                      <div>
                        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-gray-500">Themenfelder</p>
                        <div className="flex flex-wrap gap-1">
                          {themenfelder.map((t) => (
                            <span key={t} className="rounded-full bg-green-100 px-2 py-0.5 text-xs text-green-800">{t}</span>
                          ))}
                        </div>
                      </div>
                    ) : null}
                    {zielgruppe && (
                      <div>
                        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-gray-500">Zielgruppe</p>
                        <p className="text-gray-800">{zielgruppe}</p>
                      </div>
                    )}
                    {foerderart.length ? (
                      <div>
                        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-gray-500">Förderart</p>
                        <div className="flex flex-wrap gap-1">
                          {foerderart.map((f) => (
                            <span key={f} className="rounded-full bg-blue-100 px-2 py-0.5 text-xs text-blue-800">{f}</span>
                          ))}
                        </div>
                      </div>
                    ) : null}
                    {weiterleitungshinweis && (
                      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2">
                        <p className="mb-1 text-xs font-medium text-amber-700">Weiterleitungshinweis</p>
                        <p className="text-sm text-amber-800">{weiterleitungshinweis}</p>
                      </div>
                    )}
                  </div>
                )
              })()
            : (
              <p className="text-sm italic text-gray-400">
                Noch keine KI-Analyse. Klicke auf "▶ KI-Analyse starten".
              </p>
            )}
        </div>

        {/* Notizen */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <h2 className="mb-2 text-base font-semibold text-gray-900">Interne Notizen</h2>
          <textarea
            rows={4}
            defaultValue={anfrage.notizen ?? ''}
            onChange={(e) => { setNotizen(e.target.value); setNotizenGeaendert(true) }}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            placeholder="Notizen zur Anfrage…"
          />
          {notizenGeaendert && (
            <button
              onClick={() => updateMutation.mutate({ notizen })}
              disabled={updateMutation.isPending}
              className="mt-2 rounded-md bg-blue-600 px-3 py-1.5 text-sm text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {updateMutation.isPending ? 'Wird gespeichert…' : 'Notizen speichern'}
            </button>
          )}
        </div>
      </div>

      {/* Seitenleiste */}
      <div className="space-y-4">
        {/* Status ändern */}
        <div className="rounded-lg border border-gray-200 bg-white p-4">
          <h3 className="mb-3 text-sm font-semibold text-gray-900">Status ändern</h3>
          <div className="space-y-1">
            {STATUS_OPTIONEN.map((s) => (
              <button
                key={s}
                onClick={() => updateMutation.mutate({ status: s })}
                disabled={anfrage.status === s || updateMutation.isPending}
                className={`w-full rounded-md px-3 py-2 text-left text-sm transition-colors ${
                  anfrage.status === s
                    ? 'bg-blue-50 font-medium text-blue-700'
                    : 'text-gray-600 hover:bg-gray-50 disabled:opacity-50'
                }`}
              >
                <StatusBadge status={s} />
              </button>
            ))}
          </div>
        </div>

        {/* Metadaten */}
        <div className="rounded-lg border border-gray-200 bg-white p-4 text-sm">
          <h3 className="mb-3 font-semibold text-gray-900">Details</h3>
          <dl className="space-y-2">
            <div>
              <dt className="text-gray-500">Organisation</dt>
              <dd className="font-medium">
                {organisation
                  ? organisation.name
                  : anfrage.organisations_id
                    ? 'wird geladen…'
                    : <span className="italic font-normal text-gray-400">keine verknüpft</span>}
              </dd>
            </div>
            <div>
              <dt className="text-gray-500">Antragsteller-Typ</dt>
              <dd className="font-medium">
                {ANTRAGSTELLER_TYP_LABEL[anfrage.antragsteller_typ] ?? anfrage.antragsteller_typ}
              </dd>
            </div>
            {anfrage.gewuenschter_betrag && (
              <div>
                <dt className="text-gray-500">Gewünschter Betrag</dt>
                <dd className="font-medium">{Number(anfrage.gewuenschter_betrag).toLocaleString('de-DE')} €</dd>
              </div>
            )}
            {anfrage.foerderart_wunsch && anfrage.foerderart_wunsch.length > 0 && (
              <div>
                <dt className="text-gray-500">Förderarten</dt>
                <dd>{anfrage.foerderart_wunsch.join(', ')}</dd>
              </div>
            )}
          </dl>
        </div>
      </div>
    </div>
  )
}
