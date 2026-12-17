import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm, Controller } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  autofillFoerderprogramm,
  createFoerderprogramm,
  dublettenCheck,
  updateFoerderprogramm,
} from '../../api/foerderprogramme'
import { KiBadge } from '../../components/ui/KiBadge'
import {
  ANTRAGSBERECHTIGTE_OPTIONEN,
  FOERDERARTEN_OPTIONEN,
  PROGRAMM_REGION_OPTIONEN,
  THEMENFELDER_OPTIONEN,
  ZIELGRUPPEN_DEMOGRAFIE_OPTIONEN,
} from '../../constants/taxonomie'
import type {
  DublettenKandidat,
  Foerderprogramm,
  FoerderprogrammAutofillResponse,
  KiHerkunft,
} from '../../types'

// KI-befüllbare Felder (spiegelt KI_FELDER_FOERDERPROGRAMM im Backend).
const KI_FELDER = [
  'name', 'foerdergeber', 'beschreibung', 'foerderarten',
  'themenfelder', 'zielgruppen', 'region', 'betrag_max', 'frist',
] as const

const schema = z.object({
  name:          z.string().min(2, 'Name muss mindestens 2 Zeichen haben'),
  foerdergeber:  z.string().min(2, 'Fördergeber ist ein Pflichtfeld'),
  quellen_url:   z.string().url('Bitte eine gültige URL angeben'),
  beschreibung:  z.string().max(2000, 'Maximal 2000 Zeichen').optional(),
  foerderarten:  z.array(z.string()),
  themenfelder:  z.array(z.string()),
  zielgruppen:   z.array(z.string()),
  region:        z.array(z.string()),
  betrag_min:    z.number().nonnegative().optional(),
  betrag_max:    z.number().nonnegative().optional(),
  frist:         z.string().optional(),
  zuletzt_geprueft: z.string().optional(),
})
type FormData = z.infer<typeof schema>

function toggleItem(current: string[], value: string): string[] {
  return current.includes(value) ? current.filter((v) => v !== value) : [...current, value]
}

function num(v: string | null | undefined): number | undefined {
  if (v == null || v === '') return undefined
  const n = Number(v)
  return Number.isNaN(n) ? undefined : n
}

export function FoerderprogrammForm({ programm }: { programm?: Foerderprogramm }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const istEdit = !!programm

  const [autofillUrl, setAutofillUrl] = useState(programm?.quellen_url ?? '')
  const [autofillFehler, setAutofillFehler] = useState<string | null>(null)
  const [kiHerkunft, setKiHerkunft] = useState<KiHerkunft>(programm?.ki_herkunft ?? {})
  const [dubletten, setDubletten] = useState<DublettenKandidat[] | null>(null)
  const [dublettenGeprueft, setDublettenGeprueft] = useState(istEdit)  // im Edit-Modus nicht nötig

  const { register, handleSubmit, control, setValue, getValues, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: programm?.name ?? '',
      foerdergeber: programm?.foerdergeber ?? '',
      quellen_url: programm?.quellen_url ?? '',
      beschreibung: programm?.beschreibung ?? '',
      foerderarten: programm?.foerderarten ?? [],
      themenfelder: programm?.themenfelder ?? [],
      zielgruppen: programm?.zielgruppen ?? [],
      region: programm?.region ?? [],
      betrag_min: num(programm?.betrag_min),
      betrag_max: num(programm?.betrag_max),
      frist: programm?.frist ?? undefined,
      zuletzt_geprueft: programm?.zuletzt_geprueft ?? undefined,
    },
  })

  function markiereAlsManuell(feld: string) {
    setKiHerkunft((prev) => {
      if (!prev[feld]?.ki_ursprung) return prev
      return { ...prev, [feld]: { ...prev[feld], manuell_bearbeitet: true } }
    })
  }

  function zeigeKiBadge(feld: string): boolean {
    return !!kiHerkunft[feld]?.ki_ursprung && !kiHerkunft[feld]?.manuell_bearbeitet
  }

  const autofillMutation = useMutation({
    mutationFn: (url: string) => autofillFoerderprogramm(url),
    onSuccess: (data: FoerderprogrammAutofillResponse) => {
      setAutofillFehler(null)
      if (data.fehler) { setAutofillFehler(data.fehler); return }

      const jetzt = new Date().toISOString()
      const neu: KiHerkunft = { ...kiHerkunft }

      for (const feld of KI_FELDER) {
        const eintrag = data[feld] as { wert: unknown } | undefined
        if (!eintrag) continue
        const wert = eintrag.wert
        const hatWert = Array.isArray(wert) ? wert.length > 0 : wert != null && wert !== ''
        if (hatWert) {
          neu[feld] = {
            ki_ursprung: true, manuell_bearbeitet: false,
            ki_zeitpunkt: jetzt,
            ki_quelle: data.ki_quelle ?? undefined,
          }
        }
      }

      // URL, aus der wir gecrawlt haben, als quellen_url übernehmen (falls leer)
      if (!getValues('quellen_url') && autofillUrl) setValue('quellen_url', autofillUrl)
      if (data.name?.wert) setValue('name', data.name.wert as string)
      if (data.foerdergeber?.wert) setValue('foerdergeber', data.foerdergeber.wert as string)
      if (data.beschreibung?.wert) setValue('beschreibung', data.beschreibung.wert as string)
      const setListe = (feld: 'foerderarten' | 'themenfelder' | 'zielgruppen' | 'region', v?: string[]) => {
        if (v && v.length > 0) setValue(feld, v)
      }
      setListe('foerderarten', data.foerderarten?.wert as string[] | undefined)
      setListe('themenfelder', data.themenfelder?.wert as string[] | undefined)
      setListe('zielgruppen', data.zielgruppen?.wert as string[] | undefined)
      setListe('region', data.region?.wert as string[] | undefined)
      if (data.betrag_max?.wert != null) setValue('betrag_max', data.betrag_max.wert as number)
      if (data.frist?.wert) setValue('frist', data.frist.wert as string)

      setKiHerkunft(neu)
      setDublettenGeprueft(false)  // Inhalt geändert → Dublettencheck erneut
    },
    onError: () => setAutofillFehler('Autofill fehlgeschlagen. Bitte erneut versuchen.'),
  })

  const speicherMutation = useMutation({
    mutationFn: (data: FormData) => {
      const payload = {
        ...data,
        beschreibung: data.beschreibung || null,
        frist: data.frist || null,
        zuletzt_geprueft: data.zuletzt_geprueft || null,
        ki_herkunft: Object.keys(kiHerkunft).length > 0 ? kiHerkunft : undefined,
      }
      return istEdit
        ? updateFoerderprogramm(programm!.id, payload)
        : createFoerderprogramm(payload)
    },
    onSuccess: (p) => {
      queryClient.invalidateQueries({ queryKey: ['foerderprogramme'] })
      queryClient.invalidateQueries({ queryKey: ['foerderprogramm', p.id] })
      navigate(`/foerderprogramme/${p.id}`)
    },
  })

  const dublettenMutation = useMutation({
    mutationFn: (data: FormData) => dublettenCheck(data.name, data.beschreibung),
    onSuccess: (res, data) => {
      setDublettenGeprueft(true)
      if (res.kandidaten.length > 0) {
        setDubletten(res.kandidaten)  // Warnung anzeigen, Nutzer entscheidet
      } else {
        speicherMutation.mutate(data)
      }
    },
    onError: (_e, data) => {
      // Dublettencheck ist nur beratend — bei Fehler direkt speichern
      setDublettenGeprueft(true)
      speicherMutation.mutate(data)
    },
  })

  function onSubmit(data: FormData) {
    // Beim Anlegen zuerst Dublettencheck (einmalig), danach speichern.
    if (!istEdit && !dublettenGeprueft) {
      dublettenMutation.mutate(data)
      return
    }
    speicherMutation.mutate(data)
  }

  const speicherLaeuft = speicherMutation.isPending || dublettenMutation.isPending

  return (
    <div className="p-6 max-w-2xl">
      <h2 className="mb-6 text-xl font-semibold text-gray-900">
        {istEdit ? 'Förderprogramm bearbeiten' : 'Förderprogramm anlegen'}
      </h2>

      {/* KI-Autofill */}
      <div className="mb-6 rounded-lg border border-purple-200 bg-purple-50 p-4">
        <p className="mb-2 text-sm font-medium text-purple-900">
          Programm-URL eingeben — KI füllt das Formular automatisch vor
        </p>
        <div className="flex gap-2">
          <input
            type="url"
            value={autofillUrl}
            onChange={(e) => setAutofillUrl(e.target.value)}
            placeholder="https://foerdergeber.de/programm"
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
        {autofillFehler && <p className="mt-2 text-xs text-red-700">{autofillFehler}</p>}
      </div>

      {/* Dubletten-Warnung */}
      {dubletten && dubletten.length > 0 && (
        <div className="mb-6 rounded-lg border border-amber-300 bg-amber-50 p-4">
          <p className="mb-2 text-sm font-medium text-amber-900">
            Es gibt bereits {dubletten.length} ähnliche{dubletten.length === 1 ? 's' : ''} Programm{dubletten.length === 1 ? '' : 'e'} — meintest du eins davon?
          </p>
          <ul className="mb-3 space-y-1">
            {dubletten.map((d) => (
              <li key={d.id} className="text-sm text-amber-800">
                <a href={`/foerderprogramme/${d.id}`} target="_blank" rel="noreferrer" className="font-medium underline">
                  {d.name}
                </a>
                <span className="text-amber-600"> · {d.foerdergeber} · {Math.round(d.aehnlichkeit * 100)} % Ähnlichkeit</span>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => { setDubletten(null); speicherMutation.mutate(getValues()) }}
              className="rounded-md bg-amber-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-700"
            >
              Trotzdem neu anlegen
            </button>
            <button
              type="button"
              onClick={() => setDubletten(null)}
              className="rounded-md border border-amber-300 px-3 py-1.5 text-sm text-amber-800 hover:bg-amber-100"
            >
              Abbrechen
            </button>
          </div>
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5 rounded-lg border border-gray-200 bg-white p-6">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Name <span className="text-red-500">*</span>
              {zeigeKiBadge('name') && <KiBadge />}
            </label>
            <input
              {...register('name', { onChange: () => { markiereAlsManuell('name'); setDublettenGeprueft(false) } })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              placeholder="Name des Förderprogramms"
            />
            {errors.name && <p className="mt-1 text-xs text-red-600">{errors.name.message}</p>}
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Fördergeber <span className="text-red-500">*</span>
              {zeigeKiBadge('foerdergeber') && <KiBadge />}
            </label>
            <input
              {...register('foerdergeber', { onChange: () => markiereAlsManuell('foerdergeber') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              placeholder="z. B. Stiftung XY"
            />
            {errors.foerdergeber && <p className="mt-1 text-xs text-red-600">{errors.foerdergeber.message}</p>}
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Programm-URL <span className="text-red-500">*</span>
            </label>
            <input
              {...register('quellen_url')}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              placeholder="https://…"
            />
            {errors.quellen_url && <p className="mt-1 text-xs text-red-600">{errors.quellen_url.message}</p>}
          </div>
        </div>

        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">
            Beschreibung <span className="text-xs text-gray-400">(max. 2.000 Zeichen)</span>
            {zeigeKiBadge('beschreibung') && <KiBadge />}
          </label>
          <textarea
            rows={5}
            {...register('beschreibung', { onChange: () => { markiereAlsManuell('beschreibung'); setDublettenGeprueft(false) } })}
            placeholder="Worum geht es, wer wird gefördert, wofür…"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {errors.beschreibung && <p className="mt-1 text-xs text-red-600">{errors.beschreibung.message}</p>}
        </div>

        {/* Themenfelder */}
        <TagFeld
          label="Themenfelder" farbe="blue" optionen={[...THEMENFELDER_OPTIONEN]}
          control={control} name="themenfelder"
          badge={zeigeKiBadge('themenfelder')}
          onToggle={() => markiereAlsManuell('themenfelder')}
        />

        {/* Förderarten */}
        <TagFeld
          label="Förderarten" farbe="green" optionen={[...FOERDERARTEN_OPTIONEN]}
          control={control} name="foerderarten"
          badge={zeigeKiBadge('foerderarten')}
          onToggle={() => markiereAlsManuell('foerderarten')}
        />

        {/* Zielgruppen — Antragsberechtigte (filternd) + Demografie */}
        <TagFeld
          label="Antragsberechtigte" hinweis="wer beantragen darf — filtert im Matching"
          farbe="purple" optionen={[...ANTRAGSBERECHTIGTE_OPTIONEN, ...ZIELGRUPPEN_DEMOGRAFIE_OPTIONEN]}
          control={control} name="zielgruppen"
          badge={zeigeKiBadge('zielgruppen')}
          onToggle={() => markiereAlsManuell('zielgruppen')}
        />

        {/* Region */}
        <TagFeld
          label="Region" farbe="gray" optionen={PROGRAMM_REGION_OPTIONEN}
          control={control} name="region"
          badge={zeigeKiBadge('region')}
          onToggle={() => markiereAlsManuell('region')}
        />

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">Förderbetrag min. (€)</label>
            <input
              type="number"
              {...register('betrag_min', { setValueAs: (v) => v === '' ? undefined : Number(v) })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              placeholder="z. B. 500"
            />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Förderbetrag max. (€)
              {zeigeKiBadge('betrag_max') && <KiBadge />}
            </label>
            <input
              type="number"
              {...register('betrag_max', {
                setValueAs: (v) => v === '' ? undefined : Number(v),
                onChange: () => markiereAlsManuell('betrag_max'),
              })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              placeholder="z. B. 10000"
            />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Antragsfrist
              {zeigeKiBadge('frist') && <KiBadge />}
            </label>
            <input
              type="date"
              {...register('frist', { onChange: () => markiereAlsManuell('frist') })}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            <p className="mt-1 text-xs text-gray-400">Leer = laufend/offen.</p>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">Zuletzt geprüft</label>
            <input
              type="date"
              {...register('zuletzt_geprueft')}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            <p className="mt-1 text-xs text-gray-400">Wann du die Daten zuletzt verifiziert hast.</p>
          </div>
        </div>

        {speicherMutation.isError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            Fehler beim Speichern. Möglicherweise existiert bereits ein Programm mit dieser URL.
          </p>
        )}

        <div className="flex gap-3">
          <button
            type="submit"
            disabled={speicherLaeuft}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {speicherLaeuft ? 'Wird gespeichert…' : istEdit ? 'Änderungen speichern' : 'Programm speichern'}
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

function TagFeld({ label, hinweis, farbe, optionen, control, name, badge, onToggle }: {
  label: string
  hinweis?: string
  farbe: 'blue' | 'green' | 'purple' | 'gray'
  optionen: string[]
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  control: any
  name: 'themenfelder' | 'foerderarten' | 'zielgruppen' | 'region'
  badge?: boolean
  onToggle: () => void
}) {
  const aktiv: Record<string, string> = {
    blue: 'bg-blue-600 text-white',
    green: 'bg-green-600 text-white',
    purple: 'bg-purple-600 text-white',
    gray: 'bg-gray-600 text-white',
  }
  return (
    <div>
      <label className="mb-2 block text-sm font-medium text-gray-700">
        {label}
        {hinweis && <span className="ml-1 text-xs font-normal text-gray-400">({hinweis})</span>}
        {badge != null && <KiBadge />}
      </label>
      <Controller
        name={name}
        control={control}
        render={({ field }) => (
          <div className="flex flex-wrap gap-2">
            {optionen.map((opt) => (
              <button
                key={opt}
                type="button"
                onClick={() => { field.onChange(toggleItem(field.value, opt)); onToggle() }}
                className={`rounded-full px-3 py-1 text-sm transition-colors ${
                  field.value.includes(opt) ? aktiv[farbe] : 'border border-gray-300 text-gray-600 hover:bg-gray-50'
                }`}
              >
                {opt}
              </button>
            ))}
          </div>
        )}
      />
    </div>
  )
}