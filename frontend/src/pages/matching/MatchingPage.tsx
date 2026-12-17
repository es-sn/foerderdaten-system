import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { runMatching, fetchLastMatching, fetchMatchingFortschritt } from '../../api/matching'
import { fetchSuchprofil } from '../../api/suchprofile'
import { fetchMerkliste, addToMerkliste, removeFromMerkliste } from '../../api/merkliste'
import { fetchFeedback, setFeedback, removeFeedback } from '../../api/feedback'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { FristAnzeige } from '../../components/ui/FristAnzeige'
import { PruefalterBadge } from '../../components/ui/PruefalterBadge'
import type { FeedbackBewertung, MatchingResponse, MatchingTreffer, MerklisteEintrag } from '../../types'

function scoreColor(score: number): string {
  if (score >= 0.7) return 'bg-green-100 text-green-800'
  if (score >= 0.4) return 'bg-yellow-100 text-yellow-800'
  return 'bg-gray-100 text-gray-600'
}

function formatDatum(iso: string): string {
  return new Date(iso).toLocaleString('de-DE', {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}

interface TrefferCardProps {
  t: MatchingTreffer
  merklisteEintrag: MerklisteEintrag | undefined
  onMerken: () => void
  onEntmerken: (id: string) => void
  merkenPending: boolean
  anfrage_id: string | null
  feedback: FeedbackBewertung | undefined
  onFeedback: (bewertung: FeedbackBewertung) => void
  feedbackPending: boolean
}

function TrefferCard({
  t, merklisteEintrag, onMerken, onEntmerken, merkenPending, anfrage_id,
  feedback, onFeedback, feedbackPending,
}: TrefferCardProps) {
  const aufMerkliste = !!merklisteEintrag

  return (
    <div className="rounded-lg border border-gray-200 bg-white p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-semibold text-gray-900">{t.name}</h3>
          <p className="text-sm text-gray-500">{t.foerdergeber}</p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${scoreColor(t.gesamt_score)}`}>
            {(t.gesamt_score * 100).toFixed(0)} %
          </span>
          {/* Relevanz-Feedback der Beraterin (Lernschleife) */}
          <div className="flex items-center gap-1">
            <button
              onClick={() => onFeedback('relevant')}
              disabled={feedbackPending}
              title="Als relevanten Treffer bewerten"
              className={`rounded-md px-2 py-1 text-sm disabled:opacity-50 ${
                feedback === 'relevant'
                  ? 'bg-green-100 text-green-700'
                  : 'border border-gray-300 text-gray-400 hover:bg-gray-50'
              }`}
            >
              👍
            </button>
            <button
              onClick={() => onFeedback('nicht_relevant')}
              disabled={feedbackPending}
              title="Als nicht passend bewerten"
              className={`rounded-md px-2 py-1 text-sm disabled:opacity-50 ${
                feedback === 'nicht_relevant'
                  ? 'bg-red-100 text-red-700'
                  : 'border border-gray-300 text-gray-400 hover:bg-gray-50'
              }`}
            >
              👎
            </button>
          </div>
          {anfrage_id && (
            aufMerkliste ? (
              <button
                onClick={() => onEntmerken(merklisteEintrag.id)}
                disabled={merkenPending}
                title="Von Merkliste entfernen"
                className="rounded-md bg-amber-100 px-2.5 py-1 text-sm text-amber-700 hover:bg-amber-200 disabled:opacity-50"
              >
                ★ Gemerkt
              </button>
            ) : (
              <button
                onClick={onMerken}
                disabled={merkenPending}
                title="Zur Merkliste hinzufügen"
                className="rounded-md border border-gray-300 px-2.5 py-1 text-sm text-gray-500 hover:bg-gray-50 disabled:opacity-50"
              >
                ☆ Merken
              </button>
            )
          )}
        </div>
      </div>

      {/* Tags */}
      <div className="mb-3 flex flex-wrap gap-1">
        {t.themenfelder.map((th) => (
          <span key={th} className="rounded-full bg-blue-50 px-2 py-0.5 text-xs text-blue-700">{th}</span>
        ))}
        {t.foerderarten.map((f) => (
          <span key={f} className="rounded-full bg-green-50 px-2 py-0.5 text-xs text-green-700">{f}</span>
        ))}
      </div>

      {/* Metadaten */}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-gray-600 sm:grid-cols-3">
        {t.region.length > 0 && (
          <div>
            <dt className="text-gray-400">Region</dt>
            <dd>{t.region.join(', ')}</dd>
          </div>
        )}
        {(t.betrag_min || t.betrag_max) && (
          <div>
            <dt className="text-gray-400">Förderbetrag</dt>
            <dd>
              {t.betrag_min ? Number(t.betrag_min).toLocaleString('de-DE') + ' €' : '—'}
              {' – '}
              {t.betrag_max ? Number(t.betrag_max).toLocaleString('de-DE') + ' €' : 'offen'}
            </dd>
          </div>
        )}
        {t.frist && (
          <div>
            <dt className="text-gray-400">Frist</dt>
            {/* B-14: Restlaufzeit statt blankem Datum — ein Programm kann morgen unsichtbar sein */}
            <dd><FristAnzeige frist={t.frist} /></dd>
          </div>
        )}
        <div>
          <dt className="text-gray-400">Status</dt>
          <dd>{t.antragsstatus}</dd>
        </div>
        {/* D-14: Wie alt sind die Angaben? Entscheidet, ob die Beraterin ihnen traut. */}
        <div>
          <dt className="text-gray-400">Aktualität</dt>
          <dd>
            <PruefalterBadge
              zuletztGeprueft={t.zuletzt_geprueft}
              manuellGepflegt={t.manuell_gepflegt}
              schlicht
            />
          </dd>
        </div>
      </dl>

      {/* Scores */}
      <div className="mt-3 flex flex-wrap gap-3 border-t border-gray-100 pt-3 text-xs text-gray-500">
        <span>Tag: <strong>{(t.tag_score * 100).toFixed(0)} %</strong></span>
        <span>Vektor: <strong>{(t.vektor_score * 100).toFixed(0)} %</strong></span>
        {t.ki_score !== null && (
          <span>KI: <strong>{(t.ki_score * 100).toFixed(0)} %</strong></span>
        )}
      </div>

      {/* KI-Begründung */}
      {t.begruendung && (
        <p className="mt-2 rounded-md bg-blue-50 px-3 py-2 text-xs text-blue-800">
          💡 {t.begruendung}
        </p>
      )}

      {/* D-09: dasselbe Angebot aus anderen Quellen — nicht als eigener Treffer gezählt */}
      {t.auch_gelistet && t.auch_gelistet.length > 0 && (
        <p className="mt-2 text-xs text-gray-500">
          Auch gelistet als:{' '}
          {t.auch_gelistet.map((d, i) => (
            <span key={d.foerderprogramm_id}>
              {i > 0 && ' · '}
              <Link to={`/foerderprogramme/${d.foerderprogramm_id}`} className="text-blue-600 hover:underline">
                {d.name}
              </Link>
            </span>
          ))}
        </p>
      )}

      {/* Quellen-Links: bei kuratierten Programmen zeigt quellen_url auf den Richtlinientext,
          beantragt wird auf der Seite der Bewilligungsstelle (D-21). */}
      {(t.antragsseite || t.quellen_url) && (
        <div className="mt-3 flex flex-wrap gap-3">
          {t.antragsseite && (
            <a
              href={t.antragsseite}
              target="_blank"
              rel="noreferrer"
              className="text-xs text-blue-600 hover:underline"
            >
              Zum Antrag →
            </a>
          )}
          {t.quellen_url && (
            <a
              href={t.quellen_url}
              target="_blank"
              rel="noreferrer"
              className={t.antragsseite ? 'text-xs text-gray-500 hover:underline' : 'text-xs text-blue-600 hover:underline'}
            >
              {t.antragsseite ? 'Richtlinientext →' : 'Zum Förderprogramm →'}
            </a>
          )}
        </div>
      )}
    </div>
  )
}

function ErgebnisHeader({ data, merkliste, anfrage_id }: {
  data: MatchingResponse
  merkliste: MerklisteEintrag[]
  anfrage_id: string | null
}) {
  return (
    <div className="mb-4 space-y-2">
      {/* Statistik-Leiste */}
      <div className="flex flex-wrap gap-3 rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-xs text-gray-600">
        <span>
          <strong className="text-gray-900">{data.anzahl_treffer}</strong> Treffer
        </span>
        <span className="text-gray-300">|</span>
        <span>Stufen: {data.stufe1_count} → {data.stufe2_count} → {data.stufe3_count}</span>
        <span className="text-gray-300">|</span>
        <span>Laufzeit: {data.laufzeit_ms} ms</span>
        {data.ki_reranking_gelaufen && (
          <>
            <span className="text-gray-300">|</span>
            <span className="font-medium text-blue-600">✦ KI-Reranking aktiv</span>
          </>
        )}
        {data.ki_reranking_aktiv && !data.ki_reranking_gelaufen && (
          <>
            <span className="text-gray-300">|</span>
            <span className="font-medium text-amber-700">⚠ ohne KI-Bewertung</span>
          </>
        )}
        {anfrage_id && merkliste.length > 0 && (
          <>
            <span className="text-gray-300">|</span>
            <span className="font-medium text-amber-600">★ {merkliste.length} gemerkt</span>
          </>
        )}
      </div>

      {/* C-15: Stufe 4 war angefordert, lief aber nicht — der stille Fallback wird hier laut.
          Ohne diesen Hinweis sieht eine Liste ohne Claude-Urteil genauso aus wie eine mit. */}
      {data.ki_hinweis && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <span className="font-semibold">Hinweis: </span>{data.ki_hinweis}
        </div>
      )}

      {/* Cache- und Zeitstempel-Hinweis */}
      {data.letzter_lauf_at && (
        <div className="flex items-center gap-2 text-xs text-gray-500">
          {data.aus_cache
            ? <span className="rounded bg-green-50 px-2 py-0.5 text-green-700 font-medium">♻ Aus Cache</span>
            : <span className="rounded bg-gray-100 px-2 py-0.5 text-gray-600">Neu berechnet</span>
          }
          <span>vom {formatDatum(data.letzter_lauf_at)}</span>
        </div>
      )}
    </div>
  )
}

/**
 * Fortschritt während POST /matching wartet (E-14 Maßnahme 9). Fragt jede Sekunde den Stand ab.
 * Die Bewertung läuft in mehreren parallelen Claude-Aufrufen; die Zahl springt also in Paketen,
 * meist kurz vor Schluss. Die Sekundenanzeige zeigt in der Zwischenzeit, dass es weitergeht.
 */
function MatchingFortschrittsanzeige({ suchprofil_id, mitKi }: { suchprofil_id: string; mitKi: boolean }) {
  const [sekunden, setSekunden] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setSekunden((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [])

  const { data: stand } = useQuery({
    queryKey: ['matching-fortschritt', suchprofil_id],
    queryFn: () => fetchMatchingFortschritt(suchprofil_id),
    enabled: mitKi,
    refetchInterval: 1000,
    gcTime: 0,
  })

  const bewertung = mitKi && stand?.phase === 'bewertung' && stand.gesamt > 0
  const prozent = bewertung ? Math.round((stand.bewertet / stand.gesamt) * 100) : 0

  return (
    <div className="flex flex-col items-center gap-3 py-16 text-gray-500">
      <LoadingSpinner />
      <p className="text-sm">
        {bewertung
          ? `KI bewertet Programme … ${stand.bewertet} von ${stand.gesamt}`
          : 'Suche passende Programme …'}
      </p>
      {mitKi && (
        <div className="h-2 w-64 overflow-hidden rounded-full bg-gray-200">
          <div
            className="h-full bg-blue-600 transition-all duration-500"
            style={{ width: `${prozent}%` }}
          />
        </div>
      )}
      {mitKi && <p className="text-xs text-gray-400">{sekunden} s · üblich sind rund 15 s</p>}
    </div>
  )
}

export function MatchingPage() {
  const [searchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const suchprofil_id = searchParams.get('suchprofil_id')

  // Suchprofil laden um anfrage_id zu kennen
  const { data: suchprofil } = useQuery({
    queryKey: ['suchprofil', suchprofil_id],
    queryFn: () => fetchSuchprofil(suchprofil_id!),
    enabled: !!suchprofil_id,
  })
  const anfrage_id = suchprofil?.anfrage_id ?? null

  // Letztes gespeichertes Ergebnis beim Laden der Seite abrufen (B-04)
  const { data: letztesErgebnis, isLoading: letztesLaedt } = useQuery({
    queryKey: ['matching-last', suchprofil_id],
    queryFn: () => fetchLastMatching(suchprofil_id!),
    enabled: !!suchprofil_id,
  })

  // Aktuelle Merkliste laden (nur wenn Anfrage vorhanden)
  const { data: merkliste = [] } = useQuery({
    queryKey: ['merkliste', anfrage_id],
    queryFn: () => fetchMerkliste(anfrage_id!),
    enabled: !!anfrage_id,
  })

  const addMutation = useMutation({
    mutationFn: (t: MatchingTreffer) =>
      addToMerkliste({ anfrage_id: anfrage_id!, foerderprogramm_id: t.foerderprogramm_id }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['merkliste', anfrage_id] }),
  })

  const removeMutation = useMutation({
    mutationFn: (eintrag_id: string) => removeFromMerkliste(eintrag_id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['merkliste', anfrage_id] }),
  })

  // Relevanz-Feedback der Beraterin (Lernschleife, je Suchprofil — unabhängig von der Anfrage)
  const { data: feedbackList = [] } = useQuery({
    queryKey: ['feedback', suchprofil_id],
    queryFn: () => fetchFeedback(suchprofil_id!),
    enabled: !!suchprofil_id,
  })
  const feedback_map = new Map(feedbackList.map((f) => [f.foerderprogramm_id, f.bewertung]))

  const feedbackMutation = useMutation({
    mutationFn: async ({ t, bewertung }: { t: MatchingTreffer; bewertung: FeedbackBewertung }) => {
      // Gleiche Bewertung erneut geklickt → Toggle aus (zurückziehen)
      if (feedback_map.get(t.foerderprogramm_id) === bewertung) {
        await removeFeedback(suchprofil_id!, t.foerderprogramm_id)
      } else {
        await setFeedback(suchprofil_id!, t, bewertung)
      }
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['feedback', suchprofil_id] }),
  })

  // Matching-Mutation — aktualisiert auch den "last"-Cache nach Abschluss.
  // ki_reranking=false = Schnell-Modus ohne Stufe 4 (F-05 Teil b).
  const { mutate, data: neuesErgebnis, isPending, isError, variables: letzterModus } = useMutation({
    mutationFn: (ki_reranking: boolean) => runMatching(suchprofil_id!, ki_reranking),
    onSuccess: (result) => {
      // Letztes-Ergebnis-Query mit dem frischen Ergebnis invalidieren
      queryClient.setQueryData(['matching-last', suchprofil_id], result)
    },
  })

  if (!suchprofil_id) return (
    <div className="p-6 text-sm text-red-600">Kein Suchprofil angegeben.</div>
  )

  // Anzuzeigendes Ergebnis: frisches Mutations-Ergebnis hat Vorrang, sonst letztes gespeichertes
  const anzeigeErgebnis: MatchingResponse | null | undefined = neuesErgebnis ?? letztesErgebnis
  const hatLetztes = letztesErgebnis != null
  const merkliste_map = new Map(merkliste.map((e) => [e.foerderprogramm_id, e]))

  return (
    <div className="p-6 max-w-3xl">
      {/* Breadcrumb */}
      <div className="mb-4 text-sm text-gray-500">
        <Link to="/suchprofile" className="hover:underline">Suchprofile</Link>
        <span className="mx-2">›</span>
        <Link to={`/suchprofile/${suchprofil_id}`} className="hover:underline">Detail</Link>
        <span className="mx-2">›</span>
        <span>Matching</span>
      </div>

      <div className="mb-5 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">Matching-Ergebnisse</h2>
          {anfrage_id && (
            <Link to={`/anfragen/${anfrage_id}`} className="text-xs text-blue-600 hover:underline">
              → Zur verknüpften Anfrage
            </Link>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => mutate(false)}
            disabled={isPending}
            title="Ohne KI-Reranking: Antwort in unter einer Sekunde, keine API-Kosten — dafür bis zu 50 Treffer ohne KI-Begründung"
            className="rounded-md border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
          >
            {isPending && letzterModus === false ? 'Läuft…' : '⚡ Schnell'}
          </button>
          <button
            onClick={() => mutate(true)}
            disabled={isPending}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {isPending && letzterModus !== false
              ? 'Läuft…'
              : hatLetztes
                ? '↻ Erneut ausführen'
                : '🔍 Matching starten'}
          </button>
        </div>
      </div>

      {/* Startzustand — weder letztes Ergebnis noch neues vorhanden */}
      {!letztesLaedt && !anzeigeErgebnis && !isPending && !isError && (
        <div className="rounded-lg border border-gray-200 bg-white px-6 py-16 text-center text-sm text-gray-400">
          Noch kein Matching-Ergebnis vorhanden.
          <p className="mt-1 text-xs">Klicke auf "Matching starten" — das KI-Reranking (Stufe 4) verursacht Claude-API-Kosten.</p>
        </div>
      )}

      {/* Ladestate: initiales Laden des letzten Ergebnisses */}
      {letztesLaedt && (
        <div className="flex flex-col items-center gap-3 py-16 text-gray-500">
          <LoadingSpinner />
          <p className="text-sm">Lade letztes Ergebnis…</p>
        </div>
      )}

      {/* Ladestate: Matching läuft */}
      {isPending && (
        <MatchingFortschrittsanzeige suchprofil_id={suchprofil_id} mitKi={letzterModus !== false} />
      )}

      {/* Fehler */}
      {isError && (
        <div className="rounded-md bg-red-50 px-4 py-3 text-sm text-red-700">
          Matching fehlgeschlagen. Ist der API-Server erreichbar?
        </div>
      )}

      {/* Ergebnisse */}
      {!isPending && anzeigeErgebnis && (
        <>
          <ErgebnisHeader data={anzeigeErgebnis} merkliste={merkliste} anfrage_id={anfrage_id} />

          {!anfrage_id && (
            <p className="mb-3 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-700">
              Dieses Suchprofil ist keiner Anfrage zugeordnet — Merkliste nicht verfügbar.
            </p>
          )}

          {anzeigeErgebnis.treffer.length === 0 ? (
            <div className="rounded-lg border border-gray-200 bg-white px-6 py-12 text-center text-sm text-gray-400">
              Keine passenden Förderprogramme gefunden.
              <p className="mt-1 text-xs">Versuche, die Filterkriterien im Suchprofil zu lockern.</p>
            </div>
          ) : (
            <div className="space-y-4">
              {anzeigeErgebnis.treffer.map((t) => (
                <TrefferCard
                  key={t.foerderprogramm_id}
                  t={t}
                  anfrage_id={anfrage_id}
                  merklisteEintrag={merkliste_map.get(t.foerderprogramm_id)}
                  onMerken={() => addMutation.mutate(t)}
                  onEntmerken={(id) => removeMutation.mutate(id)}
                  merkenPending={addMutation.isPending || removeMutation.isPending}
                  feedback={feedback_map.get(t.foerderprogramm_id)}
                  onFeedback={(bewertung) => feedbackMutation.mutate({ t, bewertung })}
                  feedbackPending={feedbackMutation.isPending}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}