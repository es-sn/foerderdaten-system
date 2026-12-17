import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useForm, Controller } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { createOrganisation, autofillOrganisation } from '../../api/organisationen'
import { KiBadge } from '../../components/ui/KiBadge'
import { REGION_OPTIONEN, THEMENFELDER_OPTIONEN } from '../../constants/taxonomie'
import type { AutofillResponse, KiHerkunft, Rechtsform } from '../../types'

const RECHTSFORMEN = ['e_v', 'ggmbh', 'gug', 'stiftung', 'informell', 'sonstige'] as const
const RECHTSFORM_LABELS: Record<string, string> = {
  e_v: 'e.V.', ggmbh: 'gGmbH', gug: 'gUG', stiftung: 'Stiftung', informell: 'Informell', sonstige: 'Sonstige',
}
const ZIELGRUPPEN_OPTIONEN = [
  'Kinder', 'Jugendliche', 'Junge Erwachsene', 'Erwachsene', 'Senioren',
  'Familien', 'Menschen mit Behinderung', 'Geflüchtete', 'Benachteiligte',
  'Alle Altersgruppen',
]

const schema = z.object({
  name:               z.string().min(2, 'Name muss mindestens 2 Zeichen haben'),
  rechtsform:         z.enum(RECHTSFORMEN),
  region:             z.string().min(1, 'Bitte Region auswählen'),
  themenfelder:       z.array(z.string()),
  zielgruppen:        z.array(z.string()),
  kurzbeschreibung:   z.string().max(1000, 'Maximal 1000 Zeichen').optional(),
  website:            z.string().url('Ungültige URL').optional().or(z.literal('')),
  gruendungsjahr:     z.number().int().min(1800).max(new Date().getFullYear()).optional(),
  vereinsregister_nr: z.string().optional(),
})
type FormData = z.infer<typeof schema>

function toggleItem(current: string[], value: string): string[] {
  return current.includes(value)
    ? current.filter((v) => v !== value)
    : [...current, value]
}

export function OrganisationForm() {
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()

  // #2: Kommt die Beraterin aus der Anfrage-Erfassung, kehrt sie nach dem Speichern dorthin zurück
  // (mit der neuen Orga vorausgewählt) — der zwischengespeicherte Formularstand wird dort wiederhergestellt.
  const vonAnfrageNeu = (location.state as { returnTo?: string } | null)?.returnTo === 'anfrage-neu'

  const [autofillUrl, setAutofillUrl] = useState('')
  const [autofillFehler, setAutofillFehler] = useState<string | null>(null)
  const [kiHerkunft, setKiHerkunft] = useState<KiHerkunft>({})

  const { register, handleSubmit, control, setValue, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { rechtsform: 'e_v', region: 'bundesweit', themenfelder: [], zielgruppen: [] },
  })

  function markiereAlsManuell(feld: string) {
    setKiHerkunft(prev => {
      if (!prev[feld]?.ki_ursprung) return prev
      return { ...prev, [feld]: { ...prev[feld], manuell_bearbeitet: true } }
    })
  }

  function zeigeKiBadge(feld: string): boolean {
    return !!kiHerkunft[feld]?.ki_ursprung && !kiHerkunft[feld]?.manuell_bearbeitet
  }

  const autofillMutation = useMutation({
    mutationFn: (url: string) => autofillOrganisation(url),
    onSuccess: (data: AutofillResponse) => {
      setAutofillFehler(null)
      if (data.fehler) {
        setAutofillFehler(data.fehler)
        return
      }
      const jetzt = new Date().toISOString()
      const neuHerkunft: KiHerkunft = {}

      const felder: Array<keyof AutofillResponse> = [
        'name', 'rechtsform', 'region', 'themenfelder', 'zielgruppen',
        'kurzbeschreibung', 'website', 'gruendungsjahr',
      ]

      for (const feld of felder) {
        const eintrag = data[feld] as { wert: unknown } | undefined
        if (!eintrag) continue

        const wert = eintrag.wert
        const hatWert = Array.isArray(wert) ? (wert as unknown[]).length > 0 : wert != null && wert !== ''

        if (hatWert) {
          neuHerkunft[feld] = {
            ki_ursprung: true,
            manuell_bearbeitet: false,
            ki_zeitpunkt: jetzt,
            ki_quelle: data.ki_quelle ?? undefined,
          }
        }
      }

      if (data.name?.wert) setValue('name', data.name.wert as string)
      if (data.rechtsform?.wert && RECHTSFORMEN.includes(data.rechtsform.wert as Rechtsform)) {
        setValue('rechtsform', data.rechtsform.wert as Rechtsform)
      }
      if (data.region?.wert && REGION_OPTIONEN.includes(data.region.wert as string)) {
        setValue('region', data.region.wert as string)
      }
      const themenfelder = data.themenfelder?.wert as string[] | undefined
      if (themenfelder && themenfelder.length > 0) setValue('themenfelder', themenfelder)
      const zielgruppen = data.zielgruppen?.wert as string[] | undefined
      if (zielgruppen && zielgruppen.length > 0) setValue('zielgruppen', zielgruppen)
      if (data.kurzbeschreibung?.wert) setValue('kurzbeschreibung', data.kurzbeschreibung.wert as string)
      if (data.website?.wert) setValue('website', data.website.wert as string)
      if (data.gruendungsjahr?.wert) setValue('gruendungsjahr', data.gruendungsjahr.wert as number)

      setKiHerkunft(neuHerkunft)
      if (Object.keys(neuHerkunft).length === 0) {
        setAutofillFehler('Keine Felder konnten aus der Website extrahiert werden.')
      }
    },
    onError: () => {
      setAutofillFehler('Autofill fehlgeschlagen. Bitte erneut versuchen.')
    },
  })

  const mutation = useMutation({
    mutationFn: (data: FormData) => createOrganisation({
      ...data,
      zielgruppen: data.zielgruppen.length > 0 ? data.zielgruppen : undefined,
      website: data.website || undefined,
      ki_herkunft: Object.keys(kiHerkunft).length > 0 ? kiHerkunft : undefined,
    }),
    onSuccess: (org) => {
      queryClient.invalidateQueries({ queryKey: ['organisationen'] })
      navigate(
        vonAnfrageNeu ? `/anfragen/neu?organisations_id=${org.id}` : `/organisationen/${org.id}`,
      )
    },
  })

  return (
    <div className="p-6 max-w-2xl">
      <h2 className="mb-2 text-xl font-semibold text-gray-900">Organisation anlegen</h2>

      {vonAnfrageNeu && (
        <div className="mb-6 rounded-lg border border-blue-100 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          Nach dem Speichern geht es zurück zur neuen Anfrage — deine bisherigen Eingaben dort bleiben
          erhalten und diese Organisation ist dann vorausgewählt.
        </div>
      )}

      {/* KI-Autofill */}
      <div className="mb-6 rounded-lg border border-purple-200 bg-purple-50 p-4">
        <p className="mb-2 text-sm font-medium text-purple-900">
          Website-URL eingeben — KI füllt das Formular automatisch vor
        </p>
        <div className="flex gap-2">
          <input
            type="url"
            value={autofillUrl}
            onChange={(e) => setAutofillUrl(e.target.value)}
            placeholder="https://www.beispielverein.de"
            className="flex-1 rounded-md border border-purple-300 bg-white px-3 py-2 text-sm focus:border-purple-500 focus:outline-none focus:ring-1 focus:ring-purple-500"
          />
          <button
            type="button"
            disabled={!autofillUrl.startsWith('http') || autofillMutation.isPending}
            onClick={() => { setAutofillFehler(null); autofillMutation.mutate(autofillUrl) }}
            className="rounded-md bg-purple-600 px-4 py-2 text-sm font-medium text-white hover:bg-purple-700 disabled:opacity-50"
          >
            {autofillMutation.isPending ? 'Lädt…' : 'KI-Vorschlag laden'}
          </button>
        </div>
        {autofillFehler && (
          <p className="mt-2 text-xs text-red-700">{autofillFehler}</p>
        )}
        {Object.keys(kiHerkunft).length > 0 && !autofillFehler && (
          <p className="mt-2 text-xs text-purple-700">
            {Object.keys(kiHerkunft).length} Feld{Object.keys(kiHerkunft).length !== 1 ? 'er' : ''} vorausgefüllt — bitte prüfen und anpassen.
          </p>
        )}
      </div>

      <form onSubmit={handleSubmit((d) => mutation.mutate(d))} className="space-y-5 rounded-lg border border-gray-200 bg-white p-6">

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Name <span className="text-red-500">*</span>
              {zeigeKiBadge('name') && <KiBadge />}
            </label>
            <input
              {...register('name', { onChange: () => markiereAlsManuell('name') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              placeholder="Vereinsname / Organisationsname"
            />
            {errors.name && <p className="mt-1 text-xs text-red-600">{errors.name.message}</p>}
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Rechtsform <span className="text-red-500">*</span>
              {zeigeKiBadge('rechtsform') && <KiBadge />}
            </label>
            <select
              {...register('rechtsform', { onChange: () => markiereAlsManuell('rechtsform') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            >
              {RECHTSFORMEN.map((r) => (
                <option key={r} value={r}>{RECHTSFORM_LABELS[r]}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Region <span className="text-red-500">*</span>
              {zeigeKiBadge('region') && <KiBadge />}
            </label>
            <select
              {...register('region', { onChange: () => markiereAlsManuell('region') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            >
              {REGION_OPTIONEN.map((b) => (
                <option key={b} value={b}>{b}</option>
              ))}
            </select>
          </div>
        </div>

        {/* Themenfelder */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">
            Themenfelder
            <span className="ml-1 text-xs font-normal text-gray-400">(verbessert das KI-Matching)</span>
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
        </div>

        {/* Zielgruppen */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">
            Zielgruppen
            <span className="ml-1 text-xs font-normal text-gray-400">(wen die Organisation erreicht)</span>
            {zeigeKiBadge('zielgruppen') && <KiBadge />}
          </label>
          <Controller
            name="zielgruppen"
            control={control}
            render={({ field }) => (
              <div className="flex flex-wrap gap-2">
                {ZIELGRUPPEN_OPTIONEN.map((z) => (
                  <button
                    key={z}
                    type="button"
                    onClick={() => { field.onChange(toggleItem(field.value, z)); markiereAlsManuell('zielgruppen') }}
                    className={`rounded-full px-3 py-1 text-sm transition-colors ${
                      field.value.includes(z)
                        ? 'bg-purple-600 text-white'
                        : 'border border-gray-300 text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {z}
                  </button>
                ))}
              </div>
            )}
          />
        </div>

        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">
            Kurzbeschreibung <span className="text-xs text-gray-400">(max. 1.000 Zeichen)</span>
            {zeigeKiBadge('kurzbeschreibung') && <KiBadge />}
          </label>
          <textarea
            rows={4}
            {...register('kurzbeschreibung', { onChange: () => markiereAlsManuell('kurzbeschreibung') })}
            placeholder="Kurze Beschreibung der Organisation für das KI-Matching…"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {errors.kurzbeschreibung && <p className="mt-1 text-xs text-red-600">{errors.kurzbeschreibung.message}</p>}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Website
              {zeigeKiBadge('website') && <KiBadge />}
            </label>
            <input
              {...register('website', { onChange: () => markiereAlsManuell('website') })}
              placeholder="https://…"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.website && <p className="mt-1 text-xs text-red-600">{errors.website.message}</p>}
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Gründungsjahr
              {zeigeKiBadge('gruendungsjahr') && <KiBadge />}
            </label>
            <input
              type="number"
              {...register('gruendungsjahr', {
                setValueAs: (v) => v === '' ? undefined : Number(v),
                onChange: () => markiereAlsManuell('gruendungsjahr'),
              })}
              placeholder="z. B. 2005"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">Vereinsregisternummer</label>
            <input
              {...register('vereinsregister_nr')}
              placeholder="VR 12345"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </div>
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
            {mutation.isPending ? 'Wird gespeichert…' : 'Organisation speichern'}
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