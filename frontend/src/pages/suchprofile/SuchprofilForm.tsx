import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { useForm, Controller } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { createSuchprofil, ableiteSuchprofil } from '../../api/suchprofile'
import { fetchAnfrage } from '../../api/anfragen'
import { fetchOrganisation } from '../../api/organisationen'
import { KiBadge } from '../../components/ui/KiBadge'
import { ANTRAGSTELLER_TYP_OPTIONEN, FOERDERARTEN_OPTIONEN, REGION_OPTIONEN, THEMENFELDER_OPTIONEN } from '../../constants/taxonomie'
import type { KiHerkunft } from '../../types'

const PROJEKTPHASEN_OPTIONEN = ['Pilot', 'Skalierung', 'Strukturförderung', 'Projektförderung']

const schema = z.object({
  antragsteller_typ:     z.enum(['organisation', 'ehrenamtlich', 'initiative']),
  titel:                 z.string().max(200, 'Maximal 200 Zeichen').optional(),
  themenfelder:          z.array(z.string()).min(1, 'Bitte mindestens ein Themenfeld wählen'),
  foerderarten:          z.array(z.string()).optional(),
  region:                z.string().optional(),
  betrag_min:            z.number().positive().optional(),
  betrag_max:            z.number().positive().optional(),
  projektphase:          z.string().optional(),
  freitext_beschreibung: z.string().max(2000, 'Maximal 2.000 Zeichen').optional(),
  alert_aktiv:           z.boolean(),
})
type FormData = z.infer<typeof schema>

function toggleItem(current: string[], value: string): string[] {
  return current.includes(value)
    ? current.filter((v) => v !== value)
    : [...current, value]
}

export function SuchprofilForm() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const queryClient = useQueryClient()

  const anfrage_id = searchParams.get('anfrage_id') ?? undefined

  const { data: anfrage } = useQuery({
    queryKey: ['anfrage', anfrage_id],
    queryFn: () => fetchAnfrage(anfrage_id!),
    enabled: !!anfrage_id,
  })

  const { data: organisation } = useQuery({
    queryKey: ['organisation', anfrage?.organisations_id],
    queryFn: () => fetchOrganisation(anfrage!.organisations_id!),
    enabled: !!anfrage?.organisations_id,
  })

  const [kiHerkunft, setKiHerkunft] = useState<KiHerkunft>({})
  const [kiGesamtKonfidenz, setKiGesamtKonfidenz] = useState<number | null>(null)
  const [kiFehler, setKiFehler] = useState<string | null>(null)
  const [kiLaedtAb, setKiLaedtAb] = useState(false)

  const { register, handleSubmit, control, setValue, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { antragsteller_typ: 'organisation', themenfelder: [], foerderarten: [], alert_aktiv: true },
  })

  // Antragsteller-Typ aus der verknüpften Anfrage übernehmen (einmalig, sobald geladen) — die
  // Achse ist eine Eigenschaft der Anfrage; die Beraterin kann sie im Formular noch anpassen.
  const typVorbelegt = useRef(false)
  useEffect(() => {
    if (anfrage && !typVorbelegt.current) {
      setValue('antragsteller_typ', anfrage.antragsteller_typ)
      // #13: Titel-Vorschlag aus dem Projekttitel der geschärften Idee (falls vorhanden) — editierbar.
      const titelVorschlag = anfrage.projektidee?.projekttitel
      if (titelVorschlag) setValue('titel', titelVorschlag)
      typVorbelegt.current = true
    }
  }, [anfrage, setValue])

  function markiereAlsManuell(feld: string) {
    setKiHerkunft(prev => {
      if (!prev[feld]?.ki_ursprung) return prev
      return { ...prev, [feld]: { ...prev[feld], manuell_bearbeitet: true } }
    })
  }

  function zeigeKiBadge(feld: string): boolean {
    return !!kiHerkunft[feld]?.ki_ursprung && !kiHerkunft[feld]?.manuell_bearbeitet
  }

  async function handleAbleiten() {
    if (!anfrage_id) return
    setKiLaedtAb(true)
    setKiFehler(null)
    try {
      const result = await ableiteSuchprofil(anfrage_id)
      if (result.fehler) {
        setKiFehler(result.fehler)
        return
      }
      const jetzt = new Date().toISOString()
      const neuHerkunft: KiHerkunft = {}

      const felder = [
        { key: 'themenfelder', wert: result.themenfelder.wert, konfidenz: result.themenfelder.konfidenz },
        { key: 'foerderarten', wert: result.foerderarten.wert, konfidenz: result.foerderarten.konfidenz },
        { key: 'region', wert: result.region.wert, konfidenz: result.region.konfidenz },
        { key: 'betrag_min', wert: result.betrag_min.wert, konfidenz: result.betrag_min.konfidenz },
        { key: 'betrag_max', wert: result.betrag_max.wert, konfidenz: result.betrag_max.konfidenz },
        { key: 'projektphase', wert: result.projektphase.wert, konfidenz: result.projektphase.konfidenz },
        { key: 'freitext_beschreibung', wert: result.freitext_beschreibung.wert, konfidenz: result.freitext_beschreibung.konfidenz },
      ] as const

      for (const { key, wert, konfidenz } of felder) {
        const hatWert = Array.isArray(wert) ? wert.length > 0 : wert != null && wert !== ''
        if (hatWert) {
          neuHerkunft[key] = {
            ki_ursprung: true,
            manuell_bearbeitet: false,
            ki_zeitpunkt: jetzt,
            konfidenz: konfidenz ?? undefined,
            ki_quelle: result.ki_quelle ?? undefined,
          }
        }
      }

      if (result.themenfelder.wert.length > 0) setValue('themenfelder', result.themenfelder.wert)
      if (result.foerderarten.wert.length > 0) setValue('foerderarten', result.foerderarten.wert)
      if (result.region.wert) setValue('region', result.region.wert)
      if (result.projektphase.wert) setValue('projektphase', result.projektphase.wert)
      if (result.betrag_min.wert) setValue('betrag_min', result.betrag_min.wert)
      if (result.betrag_max.wert) setValue('betrag_max', result.betrag_max.wert)
      if (result.freitext_beschreibung.wert) setValue('freitext_beschreibung', result.freitext_beschreibung.wert)
      setValue('antragsteller_typ', result.antragsteller_typ)

      setKiHerkunft(neuHerkunft)
      setKiGesamtKonfidenz(result.gesamt_konfidenz)
    } catch {
      // Fehler im UI nicht direkt anzeigen — Button wird wieder aktiv
    } finally {
      setKiLaedtAb(false)
    }
  }

  const mutation = useMutation({
    mutationFn: (data: FormData) => createSuchprofil({
      ...data,
      anfrage_id,
      organisations_id: anfrage?.organisations_id ?? undefined,
      ki_herkunft: Object.keys(kiHerkunft).length > 0 ? kiHerkunft : undefined,
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['suchprofile'] })
      navigate(anfrage_id ? `/anfragen/${anfrage_id}` : '/suchprofile')
    },
  })

  return (
    <div className="p-6 max-w-2xl">
      <div className="mb-4 text-sm text-gray-500">
        {anfrage_id ? (
          <>
            <Link to={`/anfragen/${anfrage_id}`} className="hover:underline">Anfrage</Link>
            <span className="mx-2">›</span>
          </>
        ) : (
          <>
            <Link to="/suchprofile" className="hover:underline">Suchprofile</Link>
            <span className="mx-2">›</span>
          </>
        )}
        <span>Suchprofil anlegen</span>
      </div>

      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-xl font-semibold text-gray-900">Suchprofil anlegen</h2>
        {anfrage_id && (
          <button
            type="button"
            onClick={handleAbleiten}
            disabled={kiLaedtAb}
            className="flex items-center gap-1.5 rounded-md bg-purple-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-purple-700 disabled:opacity-50"
          >
            {kiLaedtAb ? (
              <>
                <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent" />
                KI leitet ab…
              </>
            ) : (
              <>✨ KI-Suchprofil ableiten</>
            )}
          </button>
        )}
      </div>

      {/* KI-Ergebnis-Hinweis */}
      {kiGesamtKonfidenz !== null && !kiFehler && (
        <div className="mb-4 rounded-lg border border-purple-100 bg-purple-50 px-4 py-3 text-sm text-purple-800">
          KI-Vorschlag geladen (Gesamt-Konfidenz: {Math.round(kiGesamtKonfidenz * 100)} %) — Felder sind vorausgefüllt und editierbar.
        </div>
      )}
      {kiFehler && (
        <div className="mb-4 rounded-lg border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-700">
          {kiFehler}
        </div>
      )}

      {/* Kontext-Block: Anfrage + Organisation */}
      {anfrage && (
        <div className="mb-5 rounded-lg border border-blue-100 bg-blue-50 p-4 text-sm">
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-blue-500">Kontext</p>
          <p className="font-medium text-blue-900 line-clamp-2">{anfrage.anliegen_freitext}</p>
          {organisation && (
            <p className="mt-1 text-blue-700">
              🏢 {organisation.name}
              <span className="ml-1 text-blue-500">
                ({organisation.rechtsform.replace('_', '.')} · {organisation.region})
              </span>
            </p>
          )}
          {!organisation && anfrage.organisations_id && (
            <p className="mt-1 text-blue-500 text-xs">Organisation wird geladen…</p>
          )}
          {!anfrage.organisations_id && (
            <p className="mt-1 text-blue-400 text-xs italic">Noch keine Organisation verknüpft</p>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit((d) => mutation.mutate(d))} className="space-y-6 rounded-lg border border-gray-200 bg-white p-6">

        {/* Titel (#13) — frei wählbar; leer → Anzeige fällt auf die Themenfelder zurück */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">
            Titel
            <span className="ml-1 text-xs font-normal text-gray-400">(optional — sonst aus Themenfeldern abgeleitet)</span>
          </label>
          <input
            type="text"
            maxLength={200}
            {...register('titel')}
            placeholder="z. B. Digitalprojekt Jugendtreff"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {errors.titel && <p className="mt-1 text-xs text-red-600">{errors.titel.message}</p>}
        </div>

        {/* Antragsteller-Typ (B-09) — steuert den Berechtigungsfilter im Matching */}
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

        {/* Themenfelder */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">
            Themenfelder <span className="text-red-500">*</span>
            {zeigeKiBadge('themenfelder') && <KiBadge />}
          </label>
          <Controller
            name="themenfelder"
            control={control}
            render={({ field }) => (
              <div className="flex flex-wrap gap-2">
                {THEMENFELDER_OPTIONEN.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => { field.onChange(toggleItem(field.value, t)); markiereAlsManuell('themenfelder') }}
                    className={`rounded-full px-3 py-1 text-sm transition-colors ${
                      field.value.includes(t)
                        ? 'bg-blue-600 text-white'
                        : 'border border-gray-300 text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            )}
          />
          {errors.themenfelder && <p className="mt-1 text-xs text-red-600">{errors.themenfelder.message}</p>}
        </div>

        {/* Förderarten */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">
            Förderarten
            {zeigeKiBadge('foerderarten') && <KiBadge />}
          </label>
          <Controller
            name="foerderarten"
            control={control}
            render={({ field }) => (
              <div className="flex flex-wrap gap-2">
                {FOERDERARTEN_OPTIONEN.map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => { field.onChange(toggleItem(field.value ?? [], f)); markiereAlsManuell('foerderarten') }}
                    className={`rounded-full px-3 py-1 text-sm transition-colors ${
                      (field.value ?? []).includes(f)
                        ? 'bg-green-600 text-white'
                        : 'border border-gray-300 text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {f}
                  </button>
                ))}
              </div>
            )}
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Region
              {zeigeKiBadge('region') && <KiBadge />}
            </label>
            <select
              {...register('region', { onChange: () => markiereAlsManuell('region') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            >
              <option value="">— Alle Regionen —</option>
              {REGION_OPTIONEN.map((b) => (
                <option key={b} value={b}>{b}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Projektphase
              {zeigeKiBadge('projektphase') && <KiBadge />}
            </label>
            <select
              {...register('projektphase', { onChange: () => markiereAlsManuell('projektphase') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            >
              <option value="">— Beliebig —</option>
              {PROJEKTPHASEN_OPTIONEN.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Mindestbetrag (€)
              {zeigeKiBadge('betrag_min') && <KiBadge />}
            </label>
            <input
              type="number"
              {...register('betrag_min', {
                setValueAs: (v) => v === '' ? undefined : Number(v),
                onChange: () => markiereAlsManuell('betrag_min'),
              })}
              placeholder="z. B. 1000"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Maximalbetrag (€)
              {zeigeKiBadge('betrag_max') && <KiBadge />}
            </label>
            <input
              type="number"
              {...register('betrag_max', {
                setValueAs: (v) => v === '' ? undefined : Number(v),
                onChange: () => markiereAlsManuell('betrag_max'),
              })}
              placeholder="z. B. 50000"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">
            Projektbeschreibung
            <span className="ml-1 text-xs font-normal text-gray-400">(primäres Matching-Signal — max. 2.000 Zeichen)</span>
            {zeigeKiBadge('freitext_beschreibung') && <KiBadge />}
          </label>
          <textarea
            rows={5}
            {...register('freitext_beschreibung', { onChange: () => markiereAlsManuell('freitext_beschreibung') })}
            placeholder="Was soll das Projekt bewirken? Ziel, Zielgruppe, Methoden, Kontext — je konkreter, desto besser das Matching…"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {errors.freitext_beschreibung && (
            <p className="mt-1 text-xs text-red-600">{errors.freitext_beschreibung.message}</p>
          )}
        </div>

        <div className="flex items-center gap-2">
          <input
            type="checkbox"
            id="alert_aktiv"
            {...register('alert_aktiv')}
            className="h-4 w-4 rounded border-gray-300 text-blue-600"
          />
          <label htmlFor="alert_aktiv" className="text-sm text-gray-700">
            Wöchentliche E-Mail-Alerts bei neuen passenden Programmen
          </label>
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
            {mutation.isPending ? 'Wird gespeichert…' : 'Suchprofil speichern'}
          </button>
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="rounded-md border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
          >
            Abbrechen
          </button>
        </div>
      </form>
    </div>
  )
}