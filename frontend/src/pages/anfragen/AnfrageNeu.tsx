import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useForm, Controller } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createAnfrage } from '../../api/anfragen'
import { fetchOrganisation, fetchOrganisationen } from '../../api/organisationen'
import { schaerfeProjektidee } from '../../api/projektideen'
import { ANTRAGSTELLER_TYP_OPTIONEN, FOERDERARTEN_OPTIONEN } from '../../constants/taxonomie'
import { lesbareIdee, PROJEKTIDEE_MAX } from '../../utils/projektidee'
import type { AnfrageProjektidee } from '../../types'

function toggleItem(current: string[], value: string): string[] {
  return current.includes(value)
    ? current.filter((v) => v !== value)
    : [...current, value]
}

const schema = z.object({
  organisations_id:     z.string().uuid().optional().or(z.literal('').transform(() => undefined)),
  antragsteller_typ:    z.enum(['organisation', 'ehrenamtlich', 'initiative']),
  anliegen_freitext:    z.string().min(10, 'Bitte mindestens 10 Zeichen eingeben').max(2000, 'Maximal 2.000 Zeichen'),
  projektidee_freitext: z.string().max(PROJEKTIDEE_MAX, 'Maximal 5.000 Zeichen').optional(),
  foerderart_wunsch:    z.array(z.string()),
  gewuenschter_betrag:  z.number().positive().optional(),
  notizen:              z.string().optional(),
})
type FormData = z.infer<typeof schema>

// #2: Zwischenspeicher für den Formularstand, wenn die Beraterin mitten in der Anfrage-Erfassung
// eine neue Organisation anlegt. sessionStorage (nicht Router-State), damit auch der „Abbrechen"-
// bzw. Zurück-Weg die Eingaben erhält.
const ENTWURF_KEY = 'anfrage-neu-entwurf'
type AnfrageEntwurf = { form: Partial<FormData>; projektideeStruktur?: AnfrageProjektidee }

export function AnfrageNeu() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const location = useLocation()
  const queryClient = useQueryClient()

  // #2: Beim Zurückkommen vom Org-Anlegen liegt der gesicherte Formularstand in sessionStorage.
  const entwurf = useMemo<AnfrageEntwurf | null>(() => {
    try {
      const raw = sessionStorage.getItem(ENTWURF_KEY)
      return raw ? (JSON.parse(raw) as AnfrageEntwurf) : null
    } catch {
      return null
    }
  }, [])

  // Query-Param (frisch angelegte Orga) gewinnt über die im Entwurf gesicherte Auswahl.
  const organisations_id =
    searchParams.get('organisations_id') ?? entwurf?.form?.organisations_id ?? undefined

  // F-03: strukturierte, geschärfte Projektidee. Sie kommt entweder aus der Projektideen-Seite
  // (Router-State, "Andock") ODER wird hier direkt aus einem groben Impuls geschärft (Impuls-Einstieg).
  // In beiden Fällen wird die Struktur 1:1 mitgespeichert (anfragen.projektidee), das Anzeigefeld
  // bekommt nur eine lesbare Zusammenfassung.
  const andockState = location.state as
    { projektidee?: AnfrageProjektidee; hinweis_foerderarten?: string[] } | null
  const andockIdee = andockState?.projektidee

  const [projektideeStruktur, setProjektideeStruktur] = useState<AnfrageProjektidee | undefined>(
    andockIdee ?? entwurf?.projektideeStruktur,
  )
  const [schaerfeLaedt, setSchaerfeLaedt] = useState(false)
  const [schaerfeFehler, setSchaerfeFehler] = useState<string | null>(null)

  const gueltigeArten = FOERDERARTEN_OPTIONEN as readonly string[]

  // Prefills für defaultValues (nur Mount-Zeitpunkt) aus dem Andock.
  const prefillProjektidee = andockIdee ? lesbareIdee(andockIdee) : undefined
  const prefillFoerderart = (andockState?.hinweis_foerderarten ?? []).filter((f) => gueltigeArten.includes(f))

  const { data: organisationen = [] } = useQuery({
    queryKey: ['organisationen'],
    queryFn: () => fetchOrganisationen(),
  })

  // Vorausgewählte Organisation laden (für Kontext-Block)
  const { data: vorausgewaehlteOrg } = useQuery({
    queryKey: ['organisation', organisations_id],
    queryFn: () => fetchOrganisation(organisations_id!),
    enabled: !!organisations_id,
  })

  const { register, control, handleSubmit, setValue, getValues, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: {
      organisations_id,
      antragsteller_typ: entwurf?.form?.antragsteller_typ ?? 'organisation',
      anliegen_freitext: entwurf?.form?.anliegen_freitext,
      foerderart_wunsch: entwurf?.form?.foerderart_wunsch ?? prefillFoerderart,
      projektidee_freitext: entwurf?.form?.projektidee_freitext ?? prefillProjektidee,
      gewuenschter_betrag: entwurf?.form?.gewuenschter_betrag,
      notizen: entwurf?.form?.notizen,
    },
  })

  // Entwurf nach dem Wiederherstellen einmalig verwerfen — ein späterer Reload soll nicht erneut befüllen.
  useEffect(() => {
    if (entwurf) {
      try { sessionStorage.removeItem(ENTWURF_KEY) } catch { /* sessionStorage nicht verfügbar */ }
    }
  }, [entwurf])

  // #2: Formularstand sichern und zum Org-Anlegen springen; OrganisationForm kehrt danach mit
  // ?organisations_id=<neu> zurück, sodass die neue Orga direkt vorausgewählt ist.
  function neueOrganisationAnlegen() {
    try {
      sessionStorage.setItem(ENTWURF_KEY, JSON.stringify({ form: getValues(), projektideeStruktur }))
    } catch { /* sessionStorage nicht verfügbar — dann eben ohne Wiederherstellung */ }
    navigate('/organisationen/neu', { state: { returnTo: 'anfrage-neu' } })
  }

  // Impuls-Einstieg: den groben Text im Projektidee-Feld zu einer strukturierten, förderfähigen
  // Beschreibung schärfen (Claude) und als anfragen.projektidee mitspeichern.
  async function handleSchaerfen() {
    const impuls = (getValues('projektidee_freitext') ?? '').trim()
    if (impuls.length < 10) {
      setSchaerfeFehler('Bitte zuerst einen groben Impuls eingeben (mind. 10 Zeichen).')
      return
    }
    // POST /projektideen/schaerfen nimmt höchstens 2.000 Zeichen; das Feld fasst seit F-08 mehr
    if (impuls.length > 2000) {
      setSchaerfeFehler('Zum Schärfen höchstens 2.000 Zeichen — bitte den Impuls kürzen.')
      return
    }
    setSchaerfeLaedt(true)
    setSchaerfeFehler(null)
    try {
      const result = await schaerfeProjektidee(impuls)
      if (result.fehler) {
        setSchaerfeFehler(result.fehler)
        return
      }
      const idee: AnfrageProjektidee = {
        projekttitel: result.projekttitel,
        kurzbeschreibung: result.kurzbeschreibung,
        zielgruppe: result.zielgruppe,
        massnahmen: result.massnahmen,
        wirkung: result.wirkung,
        laufzeit_monate: result.laufzeit_monate,
        budget_schaetzung: result.budget_schaetzung,
      }
      setProjektideeStruktur(idee)
      setValue('projektidee_freitext', lesbareIdee(idee) ?? impuls)
      // E-20 (Review Befund 36): Die Budgetschätzung ist ein Gesamtbudget, kein Förderwunsch, und
      // entscheidet in der Eignungsprüfung fest über „passt nicht“. Sie bleibt darum nur ein Hinweis.
      const gueltig = result.hinweis_foerderarten.filter((f) => gueltigeArten.includes(f))
      if (gueltig.length > 0 && getValues('foerderart_wunsch').length === 0) {
        setValue('foerderart_wunsch', gueltig)
      }
    } catch {
      setSchaerfeFehler('Verbindungsfehler beim Schärfen. Bitte erneut versuchen.')
    } finally {
      setSchaerfeLaedt(false)
    }
  }

  const mutation = useMutation({
    // Die strukturierte Projektidee wird neben den Formularfeldern mitgespeichert (F-03).
    mutationFn: (data: FormData) => createAnfrage({ ...data, projektidee: projektideeStruktur }),
    onSuccess: (anfrage) => {
      queryClient.invalidateQueries({ queryKey: ['anfragen'] })
      navigate(`/anfragen/${anfrage.id}`)
    },
  })

  return (
    <div className="p-6 max-w-2xl">
      <div className="mb-4 text-sm text-gray-500">
        {organisations_id ? (
          <>
            <Link to={`/organisationen/${organisations_id}`} className="hover:underline">Organisation</Link>
            <span className="mx-2">›</span>
          </>
        ) : (
          <>
            <Link to="/anfragen" className="hover:underline">Anfragen</Link>
            <span className="mx-2">›</span>
          </>
        )}
        <span>Neue Anfrage</span>
      </div>

      <h2 className="mb-4 text-xl font-semibold text-gray-900">Neue Anfrage erfassen</h2>

      {/* Hinweis, sobald eine strukturierte Projektidee vorliegt (Andock ODER Impuls-Einstieg) */}
      {projektideeStruktur && (
        <div className="mb-5 rounded-lg border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
          ✨ Strukturierte Projektidee erfasst (Titel, Maßnahmen, Wirkung, Zielgruppe) — sie wird
          mitgespeichert und speist später das Suchprofil. Bitte ergänze noch das{' '}
          <span className="font-medium">Anliegen</span> und wähle die Organisation.
        </div>
      )}

      {/* Kontext-Block: vorausgewählte Organisation */}
      {vorausgewaehlteOrg && (
        <div className="mb-5 rounded-lg border border-blue-100 bg-blue-50 p-4 text-sm">
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-blue-500">Kontext</p>
          <p className="font-medium text-blue-900">🏢 {vorausgewaehlteOrg.name}</p>
          <p className="text-blue-700">
            {vorausgewaehlteOrg.rechtsform.replace('_', '.')} · {vorausgewaehlteOrg.region}
          </p>
        </div>
      )}

      <form onSubmit={handleSubmit((d) => mutation.mutate(d))} className="space-y-5 rounded-lg border border-gray-200 bg-white p-6">

        {/* Organisation */}
        <div>
          <div className="mb-1 flex items-center justify-between">
            <label className="text-sm font-medium text-gray-700">Organisation</label>
            <button
              type="button"
              onClick={neueOrganisationAnlegen}
              className="text-xs text-blue-600 hover:underline"
            >
              + Neue Organisation anlegen
            </button>
          </div>
          <select
            {...register('organisations_id')}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="">— Noch nicht bekannt / später verknüpfen —</option>
            {organisationen.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name} ({org.rechtsform.replace('_', '.')}) · {org.region}
              </option>
            ))}
          </select>
          {errors.organisations_id && (
            <p className="mt-1 text-xs text-red-600">{errors.organisations_id.message}</p>
          )}
        </div>

        {/* Antragsteller-Typ (B-09) */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">Antragsteller-Typ</label>
          <Controller
            name="antragsteller_typ"
            control={control}
            render={({ field }) => (
              <div className="space-y-2">
                {ANTRAGSTELLER_TYP_OPTIONEN.map((opt) => (
                  <label
                    key={opt.wert}
                    className={`flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm ${
                      field.value === opt.wert
                        ? 'border-blue-500 bg-blue-50'
                        : 'border-gray-300 hover:bg-gray-50'
                    }`}
                  >
                    <input
                      type="radio"
                      className="mt-0.5"
                      checked={field.value === opt.wert}
                      onChange={() => field.onChange(opt.wert)}
                    />
                    <span>
                      <span className="font-medium text-gray-800">{opt.label}</span>
                      <span className="block text-xs text-gray-500">{opt.hinweis}</span>
                    </span>
                  </label>
                ))}
              </div>
            )}
          />
        </div>

        {/* Anliegen */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">
            Anliegen <span className="text-red-500">*</span>
            <span className="ml-1 text-xs font-normal text-gray-400">(max. 2.000 Zeichen)</span>
          </label>
          <textarea
            rows={4}
            {...register('anliegen_freitext')}
            placeholder="Situation und Bedarf des Vereins — warum wendet er sich an uns? z. B. 'Kleiner Sportverein, Heizung im Vereinsheim defekt, sucht Finanzierung.'"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          <p className="mt-1 text-xs text-gray-400">Der Bedarf, noch nicht die fertige Projektidee — die kommt ins Feld darunter.</p>
          {errors.anliegen_freitext && (
            <p className="mt-1 text-xs text-red-600">{errors.anliegen_freitext.message}</p>
          )}
        </div>

        {/* Projektidee — grober Impuls, per KI zu strukturierter Beschreibung schärfbar (F-03) */}
        <div>
          <div className="mb-1 flex items-center justify-between gap-2">
            <label className="text-sm font-medium text-gray-700">
              Projektidee
              <span className="ml-1 text-xs font-normal text-gray-400">(grober Impuls genügt — zum Schärfen max. 2.000 Zeichen)</span>
            </label>
            <button
              type="button"
              onClick={handleSchaerfen}
              disabled={schaerfeLaedt}
              className="flex shrink-0 items-center gap-1.5 rounded-md bg-purple-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-purple-700 disabled:opacity-50"
            >
              {schaerfeLaedt ? (
                <>
                  <span className="h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
                  KI schärft…
                </>
              ) : (
                <>✨ Zu Beschreibung schärfen</>
              )}
            </button>
          </div>
          <textarea
            rows={3}
            {...register('projektidee_freitext')}
            placeholder="Das konkrete Vorhaben, das gefördert werden soll — grober Impuls genügt, z. B. 'Jugendliche für Demokratie begeistern.'"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {errors.projektidee_freitext && (
            <p className="mt-1 text-xs text-red-600">{errors.projektidee_freitext.message}</p>
          )}
          {schaerfeFehler && (
            <p className="mt-1 text-xs text-red-600">{schaerfeFehler}</p>
          )}

          {/* Struktur-Vorschau, sobald geschärft/übernommen — zeigt die vollständige geschärfte Idee */}
          {projektideeStruktur && (
            <div className="mt-2 rounded-md border border-purple-200 bg-purple-50 px-3.5 py-3 text-sm text-purple-900">
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-purple-500">
                ✨ Geschärfte Projektidee — wird strukturiert gespeichert
              </p>
              {projektideeStruktur.projekttitel && (
                <p className="mb-1 font-semibold">{projektideeStruktur.projekttitel}</p>
              )}
              <div className="space-y-2 text-purple-800">
                {projektideeStruktur.kurzbeschreibung && (
                  <p className="whitespace-pre-wrap">{projektideeStruktur.kurzbeschreibung}</p>
                )}
                {projektideeStruktur.zielgruppe && (
                  <div>
                    <p className="text-xs font-medium uppercase tracking-wide text-purple-500">Zielgruppe</p>
                    <p>{projektideeStruktur.zielgruppe}</p>
                  </div>
                )}
                {projektideeStruktur.massnahmen && projektideeStruktur.massnahmen.length > 0 && (
                  <div>
                    <p className="text-xs font-medium uppercase tracking-wide text-purple-500">Maßnahmen</p>
                    <ul className="list-disc space-y-0.5 pl-5">
                      {projektideeStruktur.massnahmen.map((m, i) => (
                        <li key={i}>{m}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {projektideeStruktur.wirkung && (
                  <div>
                    <p className="text-xs font-medium uppercase tracking-wide text-purple-500">Erwartete Wirkung</p>
                    <p>{projektideeStruktur.wirkung}</p>
                  </div>
                )}
                {(projektideeStruktur.laufzeit_monate || projektideeStruktur.budget_schaetzung) && (
                  <div className="flex flex-wrap gap-4 border-t border-purple-200 pt-2 text-xs">
                    {projektideeStruktur.laufzeit_monate ? (
                      <span>Laufzeit: <span className="font-medium">{projektideeStruktur.laufzeit_monate} Monate</span></span>
                    ) : null}
                    {projektideeStruktur.budget_schaetzung ? (
                      <span>Budget (geschätzt): <span className="font-medium">{Number(projektideeStruktur.budget_schaetzung).toLocaleString('de-DE')} €</span></span>
                    ) : null}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Förderarten */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">
            Gewünschte Förderart
            <span className="ml-1 text-xs font-normal text-gray-400">(optional, Mehrfachauswahl)</span>
          </label>
          <Controller
            name="foerderart_wunsch"
            control={control}
            render={({ field }) => (
              <div className="flex flex-wrap gap-2">
                {FOERDERARTEN_OPTIONEN.map((art) => (
                  <button
                    key={art}
                    type="button"
                    onClick={() => field.onChange(toggleItem(field.value ?? [], art))}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                      (field.value ?? []).includes(art)
                        ? 'bg-green-600 text-white'
                        : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                    }`}
                  >
                    {art}
                  </button>
                ))}
              </div>
            )}
          />
        </div>

        {/* Betrag */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">Gewünschter Förderbetrag (€)</label>
          <input
            type="number"
            {...register('gewuenschter_betrag', { setValueAs: (v) => v === '' ? undefined : Number(v) })}
            placeholder="z. B. 5000"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {(projektideeStruktur?.budget_schaetzung ?? andockIdee?.budget_schaetzung) && (
            <p className="mt-1 text-xs text-gray-500">
              KI-Schätzung des Gesamtbudgets:{' '}
              {Number(projektideeStruktur?.budget_schaetzung ?? andockIdee?.budget_schaetzung).toLocaleString('de-DE')} € — nur
              ein Anhaltspunkt, kein Förderwunsch. Bitte den Betrag mit dem Verein klären und selbst eintragen.
            </p>
          )}
          {errors.gewuenschter_betrag && (
            <p className="mt-1 text-xs text-red-600">{errors.gewuenschter_betrag.message}</p>
          )}
        </div>

        {/* Notizen */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">Interne Notizen</label>
          <textarea
            rows={2}
            {...register('notizen')}
            placeholder="Interne Notizen (optional)…"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
        </div>

        {mutation.isError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            Fehler beim Speichern. Bitte erneut versuchen.
          </p>
        )}

        <div className="flex gap-3">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {mutation.isPending ? 'Wird gespeichert…' : 'Anfrage speichern'}
          </button>
          <button
            type="button"
            onClick={() => navigate(organisations_id ? `/organisationen/${organisations_id}` : '/anfragen')}
            className="rounded-md border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
          >
            Abbrechen
          </button>
        </div>
      </form>
    </div>
  )
}