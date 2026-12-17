import { useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { useQuery, useMutation } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { fetchAnfrage } from '../../api/anfragen'
import { fetchMerkliste } from '../../api/merkliste'
import { pruefeEignung, downloadEignungspruefungPdf } from '../../api/eignungspruefung'
import type { PdfAdressat } from '../../api/eignungspruefung'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import type { ProgrammEignung, Ampel, Passung } from '../../types'

// A-13: „datenluecke" ist kein Wert der Ampel, sondern ersetzt sie in der Anzeige.
type AnzeigeAmpel = Ampel | 'datenluecke'

const AMPEL_STIL: Record<AnzeigeAmpel, { bg: string; text: string; border: string; label: string }> = {
  berechtigt: {
    bg: 'bg-green-50', text: 'text-green-800', border: 'border-green-300',
    label: 'Berechtigt',
  },
  wahrscheinlich_berechtigt: {
    bg: 'bg-amber-50', text: 'text-amber-800', border: 'border-amber-300',
    label: 'Wahrscheinlich berechtigt',
  },
  nicht_berechtigt: {
    bg: 'bg-red-50', text: 'text-red-800', border: 'border-red-300',
    label: 'Nicht berechtigt',
  },
  datenluecke: {
    bg: 'bg-slate-50', text: 'text-slate-700', border: 'border-slate-400',
    label: 'Datenlücke – Quelle prüfen',
  },
  nicht_geprueft: {
    bg: 'bg-gray-100', text: 'text-gray-700', border: 'border-dashed border-gray-400',
    label: 'Nicht geprüft',
  },
}

// Ein belegter Ausschluss bleibt stehen — er ist eine feste Aussage, keine Lücke.
function anzeigeAmpel(e: ProgrammEignung): AnzeigeAmpel {
  return e.datenluecke && e.ampel !== 'nicht_berechtigt' ? 'datenluecke' : e.ampel
}

// A-08: zweite Achse — bewusst andere Formensprache als die Ampel (Rahmen statt Füllung),
// damit am Bildschirm sofort klar ist, dass hier eine andere Frage beantwortet wird.
const PASSUNG_STIL: Record<Passung, { bg: string; text: string; border: string; label: string }> = {
  passt: { bg: 'bg-white', text: 'text-green-700', border: 'border-green-400', label: 'Passt zum Vorhaben' },
  teilweise: { bg: 'bg-white', text: 'text-amber-700', border: 'border-amber-400', label: 'Passt teilweise' },
  passt_nicht: { bg: 'bg-white', text: 'text-red-700', border: 'border-red-400', label: 'Passt nicht zum Vorhaben' },
}

const AMPEL_REIHENFOLGE: Record<AnzeigeAmpel, number> = {
  berechtigt: 0,
  wahrscheinlich_berechtigt: 1,
  datenluecke: 2,
  nicht_geprueft: 3,
  nicht_berechtigt: 4,
}

// Das Backend liefert den Grund im FastAPI-Feld `detail` — ohne das steht dort nur
// eine generische Meldung, die auf die falsche Ursache zeigt.
function fehlermeldung(error: unknown): string {
  const detail = isAxiosError(error) ? error.response?.data?.detail : undefined
  return typeof detail === 'string' && detail
    ? detail
    : 'Eignungsprüfung fehlgeschlagen — bitte erneut versuchen.'
}

function AmpelBadge({ ampel }: { ampel: AnzeigeAmpel }) {
  const stil = AMPEL_STIL[ampel]
  return (
    <span className={`inline-block rounded-full px-3 py-0.5 text-xs font-semibold border ${stil.bg} ${stil.text} ${stil.border}`}>
      {stil.label}
    </span>
  )
}

function PassungBadge({ passung }: { passung: Passung }) {
  const stil = PASSUNG_STIL[passung]
  return (
    <span className={`inline-block rounded-full px-3 py-0.5 text-xs font-semibold border ${stil.bg} ${stil.text} ${stil.border}`}>
      {stil.label}
    </span>
  )
}

function EignungsCard({ ergebnis }: { ergebnis: ProgrammEignung }) {
  const anzeige = anzeigeAmpel(ergebnis)
  const stil = AMPEL_STIL[anzeige]
  return (
    <div className={`rounded-lg border-l-4 bg-white p-5 shadow-sm ${stil.border}`}>
      <div className="mb-2 flex items-start justify-between gap-3">
        <h3 className="font-semibold text-gray-900">{ergebnis.programm_name}</h3>
        <div className="flex shrink-0 flex-wrap justify-end gap-1.5">
          <AmpelBadge ampel={anzeige} />
          {ergebnis.passung && <PassungBadge passung={ergebnis.passung} />}
        </div>
      </div>
      <p className="text-sm text-gray-700 mb-2">{ergebnis.begruendung}</p>
      {ergebnis.passung_begruendung && (
        <p className="mb-2 text-sm text-gray-700">
          <span className="text-xs font-medium text-gray-500">Passung zum Vorhaben: </span>
          {ergebnis.passung_begruendung}
        </p>
      )}
      {ergebnis.datenluecke_hinweis && (
        <p className="mb-2 text-sm text-gray-700">
          <span className="text-xs font-medium text-slate-600">Datenlücke: </span>
          {ergebnis.datenluecke_hinweis}
        </p>
      )}
      {ergebnis.ausschluss_kriterien.length > 0 && (
        <div className="rounded-md bg-red-50 px-3 py-2">
          <p className="text-xs font-medium text-red-700 mb-1">Ausschlusskriterien:</p>
          <ul className="text-xs text-red-600 space-y-0.5">
            {ergebnis.ausschluss_kriterien.map((k, i) => (
              <li key={i}>• {k}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

export function EignungspruefungPage() {
  const { id } = useParams<{ id: string }>()
  const [ausgewaehlt, setAusgewaehlt] = useState<Set<string>>(new Set())
  const [ergebnisse, setErgebnisse] = useState<ProgrammEignung[] | null>(null)
  const [organisationsName, setOrganisationsName] = useState<string | null>(null)
  const [pdfLaeuft, setPdfLaeuft] = useState<PdfAdressat | null>(null)
  const [pdfFehler, setPdfFehler] = useState<string | null>(null)

  const { data: anfrage, isLoading: anfrageLoading } = useQuery({
    queryKey: ['anfrage', id],
    queryFn: () => fetchAnfrage(id!),
    enabled: !!id,
  })

  const { data: merkliste = [], isLoading: merklisteLoading } = useQuery({
    queryKey: ['merkliste', id],
    queryFn: () => fetchMerkliste(id!),
    enabled: !!id,
  })

  const pruefungMutation = useMutation({
    mutationFn: () => pruefeEignung(id!, Array.from(ausgewaehlt)),
    onSuccess: (data) => {
      setErgebnisse(data.ergebnisse)
      setOrganisationsName(data.organisations_name)
    },
  })

  const toggleAuswahl = (programmId: string) => {
    setAusgewaehlt((prev) => {
      const next = new Set(prev)
      if (next.has(programmId)) next.delete(programmId)
      else next.add(programmId)
      return next
    })
    setErgebnisse(null)
  }

  const alleAuswaehlen = () => {
    setAusgewaehlt(new Set(merkliste.map((e) => e.foerderprogramm_id)))
    setErgebnisse(null)
  }

  // A-12 Teil 2: Zwei Ausgaben aus denselben Ergebnissen — kein zweiter Claude-Aufruf.
  const handlePdfDownload = async (adressat: PdfAdressat) => {
    if (!ergebnisse) return
    setPdfLaeuft(adressat)
    setPdfFehler(null)
    try {
      await downloadEignungspruefungPdf(
        organisationsName ?? 'Unbekannte Organisation',
        ergebnisse,
        `eignungspruefung_${adressat}_${id?.slice(0, 8) ?? 'export'}.pdf`,
        anfrage
          ? {
              anfrage_anliegen: anfrage.anliegen_freitext,
              anfrage_projektidee: anfrage.projektidee_freitext,
              anfrage_betrag: anfrage.gewuenschter_betrag,
              anfrage_foerderarten: anfrage.foerderart_wunsch,
              anfrage_datum: anfrage.created_at,
            }
          : null,
        adressat,
        id,
      )
    } catch {
      setPdfFehler('PDF-Export fehlgeschlagen — bitte erneut versuchen.')
    } finally {
      setPdfLaeuft(null)
    }
  }

  if (anfrageLoading || merklisteLoading) return <LoadingSpinner />

  // A-12 Teil 3: gleiche Reihenfolge wie im PDF — sonst liest die Beraterin am Bildschirm
  // eine andere Liste als die, die sie ausdruckt.
  const sortiert = ergebnisse
    ? [...ergebnisse].sort((a, b) => AMPEL_REIHENFOLGE[anzeigeAmpel(a)] - AMPEL_REIHENFOLGE[anzeigeAmpel(b)])
    : null

  const berechtigt = ergebnisse?.filter((e) => anzeigeAmpel(e) === 'berechtigt').length ?? 0
  const wahrscheinlich = ergebnisse?.filter((e) => anzeigeAmpel(e) === 'wahrscheinlich_berechtigt').length ?? 0
  const nichtBerechtigt = ergebnisse?.filter((e) => anzeigeAmpel(e) === 'nicht_berechtigt').length ?? 0
  const datenluecken = ergebnisse?.filter((e) => anzeigeAmpel(e) === 'datenluecke').length ?? 0
  const passtCount = ergebnisse?.filter((e) => e.passung === 'passt').length ?? 0
  const teilweiseCount = ergebnisse?.filter((e) => e.passung === 'teilweise').length ?? 0
  const passtNichtCount = ergebnisse?.filter((e) => e.passung === 'passt_nicht').length ?? 0

  return (
    <div>
      <div className="mb-6 flex items-start justify-between">
        <div>
          <h1 className="text-xl font-bold text-gray-900">Eignungsprüfung</h1>
          {anfrage && (
            <p className="text-sm text-gray-500 mt-1">
              {anfrage.anliegen_freitext.slice(0, 80)}{anfrage.anliegen_freitext.length > 80 ? '…' : ''}
            </p>
          )}
        </div>
        {ergebnisse && (
          <div className="flex flex-col items-end gap-1">
            <div className="flex gap-2">
              <button
                onClick={() => handlePdfDownload('intern')}
                disabled={pdfLaeuft !== null}
                title="Interner Bericht: Verfahren und Modell werden genannt, Fußzeile „Internes Dokument“."
                className="rounded-md bg-gray-800 px-4 py-2 text-sm font-medium text-white hover:bg-gray-900 disabled:opacity-50"
              >
                {pdfLaeuft === 'intern' ? 'Wird erstellt…' : '↓ PDF intern'}
              </button>
              <button
                onClick={() => handlePdfDownload('organisation')}
                disabled={pdfLaeuft !== null}
                title="Bericht für die Organisation: mit Anrede, Ansprechpartnerin, nächsten Schritten und Haftungshinweis."
                className="rounded-md border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
              >
                {pdfLaeuft === 'organisation' ? 'Wird erstellt…' : '↓ PDF für die Organisation'}
              </button>
            </div>
            {pdfFehler && (
              <p className="text-xs text-red-600">{pdfFehler}</p>
            )}
          </div>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Linke Spalte: Programmauswahl */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-gray-900">Programme auswählen</h2>
            {merkliste.length > 0 && (
              <button
                onClick={alleAuswaehlen}
                className="text-xs text-blue-600 hover:underline"
              >
                Alle auswählen
              </button>
            )}
          </div>

          {merkliste.length === 0 ? (
            <div className="rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-500 italic">
              Keine Programme auf der Merkliste.{' '}
              <Link to={`/anfragen/${id}`} className="text-blue-600 hover:underline">
                Zurück zur Anfrage
              </Link>{' '}
              und Programme merken.
            </div>
          ) : (
            <div className="space-y-2">
              {merkliste.map((eintrag) => {
                const gewaehlt = ausgewaehlt.has(eintrag.foerderprogramm_id)
                return (
                  <label
                    key={eintrag.id}
                    className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors ${
                      gewaehlt ? 'border-green-400 bg-green-50' : 'border-gray-200 bg-white hover:bg-gray-50'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={gewaehlt}
                      onChange={() => toggleAuswahl(eintrag.foerderprogramm_id)}
                      className="mt-0.5 h-4 w-4 rounded border-gray-300 text-green-600"
                    />
                    <span className="text-sm text-gray-800">
                      {eintrag.foerderprogramm_name ?? '(Programm nicht gefunden)'}
                    </span>
                  </label>
                )
              })}
            </div>
          )}

          {ausgewaehlt.size > 0 && (
            <button
              onClick={() => pruefungMutation.mutate()}
              disabled={pruefungMutation.isPending}
              className="w-full rounded-md bg-green-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-green-700 disabled:opacity-50"
            >
              {pruefungMutation.isPending
                ? 'KI prüft…'
                : `${ausgewaehlt.size} Programm${ausgewaehlt.size > 1 ? 'e' : ''} prüfen`}
            </button>
          )}

          {pruefungMutation.isError && (
            <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600">
              {fehlermeldung(pruefungMutation.error)}
            </p>
          )}
        </div>

        {/* Rechte Spalte: Ergebnisse */}
        <div className="lg:col-span-2 space-y-4">
          {pruefungMutation.isPending && (
            <div className="flex flex-col items-center justify-center rounded-lg border border-gray-200 bg-white p-12 text-center">
              <LoadingSpinner />
              <p className="mt-3 text-sm text-gray-500">Claude analysiert Fördervoraussetzungen…</p>
            </div>
          )}

          {ergebnisse && !pruefungMutation.isPending && (
            <>
              {/* Zusammenfassung */}
              <div className="rounded-lg border border-gray-200 bg-white p-4">
                <div className="flex items-center justify-between mb-2">
                  <h2 className="text-sm font-semibold text-gray-900">
                    Ergebnis
                    {organisationsName && <span className="text-gray-500 font-normal"> — {organisationsName}</span>}
                  </h2>
                </div>
                <div className="flex gap-4 text-sm">
                  <span className="text-green-700 font-medium">{berechtigt}× Berechtigt</span>
                  <span className="text-amber-700 font-medium">{wahrscheinlich}× Wahrscheinlich</span>
                  <span className="text-red-700 font-medium">{nichtBerechtigt}× Nicht berechtigt</span>
                  {datenluecken > 0 && (
                    <span className="text-slate-600 font-medium">{datenluecken}× Datenlücke</span>
                  )}
                </div>
                {passtCount + teilweiseCount + passtNichtCount > 0 && (
                  <div className="mt-1 flex gap-4 text-sm text-gray-600">
                    <span>davon zum Vorhaben:</span>
                    <span>{passtCount}× passt</span>
                    <span>{teilweiseCount}× teilweise</span>
                    <span>{passtNichtCount}× passt nicht</span>
                  </div>
                )}
              </div>

              {sortiert?.map((ergebnis) => (
                <EignungsCard key={ergebnis.programm_id} ergebnis={ergebnis} />
              ))}
            </>
          )}

          {!ergebnisse && !pruefungMutation.isPending && (
            <div className="flex items-center justify-center rounded-lg border border-dashed border-gray-300 bg-gray-50 p-12 text-center">
              <div>
                <p className="text-sm text-gray-500">
                  Programme auswählen und Prüfung starten.
                </p>
                <p className="text-xs text-gray-400 mt-1">
                  Claude Sonnet prüft zweierlei getrennt: ob die Organisation antragsberechtigt ist,
                  und ob das Programm zum Vorhaben der Anfrage passt.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}