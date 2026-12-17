import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useForm, Controller } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchSuchprofil, updateSuchprofil } from '../../api/suchprofile'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { KiBadge } from '../../components/ui/KiBadge'
import { ANTRAGSTELLER_TYP_OPTIONEN, FOERDERARTEN_OPTIONEN, REGION_OPTIONEN, THEMENFELDER_OPTIONEN } from '../../constants/taxonomie'
import type { KiHerkunft } from '../../types'

const PROJEKTPHASEN_OPTIONEN = ['Pilot', 'Skalierung', 'Strukturförderung', 'Projektförderung']

const schema = z.object({
  antragsteller_typ:     z.enum(['organisation', 'ehrenamtlich', 'initiative']),
  titel:                 z.string().max(200, 'Maximal 200 Zeichen').optional(),
  themenfelder:          z.array(z.string()).min(1, 'Bitte mindestens ein Themenfeld wählen'),
  foerderarten:          z.array(z.string()),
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

export function SuchprofilEdit() {
  const { id } = useParams<{ id: string }>()

  const { data: profil, isLoading, isError } = useQuery({
    queryKey: ['suchprofil', id],
    queryFn: () => fetchSuchprofil(id!),
    enabled: !!id,
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !profil) return (
    <div className="p-6 text-sm text-red-600">Suchprofil nicht gefunden.</div>
  )

  return <SuchprofilEditForm profil={profil} id={id!} />
}

function SuchprofilEditForm({
  profil,
  id,
}: {
  profil: ReturnType<typeof fetchSuchprofil> extends Promise<infer T> ? T : never
  id: string
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  // ki_herkunft aus DB initialisieren — Badges bleiben sichtbar bis manuell bearbeitet
  const [kiHerkunft, setKiHerkunft] = useState<KiHerkunft>(profil.ki_herkunft ?? {})

  const { register, handleSubmit, control, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: {
      antragsteller_typ:     profil.antragsteller_typ,
      titel:                 profil.titel ?? '',
      themenfelder:          profil.themenfelder ?? [],
      foerderarten:          profil.foerderarten ?? [],
      region:                profil.region ?? '',
      betrag_min:            profil.betrag_min ? Number(profil.betrag_min) : undefined,
      betrag_max:            profil.betrag_max ? Number(profil.betrag_max) : undefined,
      projektphase:          profil.projektphase ?? '',
      freitext_beschreibung: profil.freitext_beschreibung ?? '',
      alert_aktiv:           profil.alert_aktiv,
    },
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

  const mutation = useMutation({
    mutationFn: (data: FormData) => updateSuchprofil(id, {
      antragsteller_typ:     data.antragsteller_typ,
      titel:                 data.titel || undefined,
      themenfelder:          data.themenfelder,
      foerderarten:          data.foerderarten,
      region:                data.region || undefined,
      betrag_min:            data.betrag_min,
      betrag_max:            data.betrag_max,
      projektphase:          data.projektphase || undefined,
      freitext_beschreibung: data.freitext_beschreibung || undefined,
      alert_aktiv:           data.alert_aktiv,
      ki_herkunft:           Object.keys(kiHerkunft).length > 0 ? kiHerkunft : undefined,
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['suchprofil', id] })
      queryClient.invalidateQueries({ queryKey: ['suchprofile'] })
      navigate(`/suchprofile/${id}`)
    },
  })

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
        <Link to={`/suchprofile/${id}`} className="hover:underline">
          {profil.themenfelder.join(', ') || 'Detail'}
        </Link>
        <span className="mx-2">›</span>
        <span>Bearbeiten</span>
      </div>

      <h2 className="mb-6 text-xl font-semibold text-gray-900">Suchprofil bearbeiten</h2>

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
                    onClick={() => { field.onChange(toggleItem(field.value, f)); markiereAlsManuell('foerderarten') }}
                    className={`rounded-full px-3 py-1 text-sm transition-colors ${
                      field.value.includes(f)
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
            placeholder="Was soll das Projekt bewirken? Ziel, Zielgruppe, Methoden, Kontext…"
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
            {mutation.isPending ? 'Wird gespeichert…' : 'Änderungen speichern'}
          </button>
          <button
            type="button"
            onClick={() => navigate(`/suchprofile/${id}`)}
            className="rounded-md border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
          >
            Abbrechen
          </button>
        </div>
      </form>
    </div>
  )
}