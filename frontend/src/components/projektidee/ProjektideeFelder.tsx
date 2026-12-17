// Gemeinsamer, kontrollierter Editor für die 7 strukturierten Projektidee-Felder (F-03).
// Wird sowohl in der Standalone-Projektideen-Seite (lokaler State) als auch im Anfrage-Bearbeiten-
// Formular (react-hook-form via Controller) genutzt — eine Quelle für UI + Logik statt Duplikate.

// Bewusst ohne `null` (nur optional/undefined) — passt direkt auf das react-hook-form/zod-Schema;
// Aufrufer mit `string | null` (z. B. ProjektideeSchaerfenResponse) adaptieren beim Übergeben.
export type ProjektideeWert = {
  projekttitel?: string
  kurzbeschreibung?: string
  zielgruppe?: string
  massnahmen?: string[]
  wirkung?: string
  laufzeit_monate?: number
  budget_schaetzung?: number
}

type Props = {
  wert: ProjektideeWert
  onChange: (next: ProjektideeWert) => void
}

function zuZahl(v: string): number | undefined {
  if (v.trim() === '') return undefined
  const n = Number(v)
  return Number.isFinite(n) ? n : undefined
}

const inputClass =
  'w-full rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-purple-500 focus:outline-none'

export function ProjektideeFelder({ wert, onChange }: Props) {
  const massnahmen = wert.massnahmen ?? []

  function set<K extends keyof ProjektideeWert>(feld: K, value: ProjektideeWert[K]) {
    onChange({ ...wert, [feld]: value })
  }

  return (
    <div className="space-y-3">
      <div>
        <label className="mb-1 block text-xs font-medium text-gray-600">Projekttitel</label>
        <input
          type="text"
          maxLength={200}
          value={wert.projekttitel ?? ''}
          onChange={(e) => set('projekttitel', e.target.value || undefined)}
          placeholder="Kurzer, prägnanter Titel"
          className={inputClass}
        />
      </div>

      <div>
        <label className="mb-1 block text-xs font-medium text-gray-600">
          Kurzbeschreibung <span className="font-normal text-gray-400">(ca. 150 Wörter)</span>
        </label>
        <textarea
          rows={5}
          maxLength={2000}
          value={wert.kurzbeschreibung ?? ''}
          onChange={(e) => set('kurzbeschreibung', e.target.value || undefined)}
          placeholder="Was das Projekt bewirken soll…"
          className={inputClass}
        />
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-xs font-medium text-gray-600">Zielgruppe</label>
          <textarea
            rows={2}
            maxLength={500}
            value={wert.zielgruppe ?? ''}
            onChange={(e) => set('zielgruppe', e.target.value || undefined)}
            placeholder="Wer profitiert vom Projekt?"
            className={inputClass}
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-gray-600">Erwartete Wirkung</label>
          <textarea
            rows={2}
            maxLength={1000}
            value={wert.wirkung ?? ''}
            onChange={(e) => set('wirkung', e.target.value || undefined)}
            placeholder="Welche Wirkung soll erzielt werden?"
            className={inputClass}
          />
        </div>
      </div>

      <div>
        <label className="mb-1 block text-xs font-medium text-gray-600">Geplante Maßnahmen</label>
        <div className="space-y-2">
          {massnahmen.map((m, i) => (
            <div key={i} className="flex gap-2">
              <input
                type="text"
                value={m}
                onChange={(e) => {
                  const next = [...massnahmen]
                  next[i] = e.target.value
                  set('massnahmen', next)
                }}
                placeholder={`Maßnahme ${i + 1}`}
                className={`flex-1 ${inputClass}`}
              />
              <button
                type="button"
                onClick={() => set('massnahmen', massnahmen.filter((_, j) => j !== i))}
                className="shrink-0 rounded-md border border-gray-300 px-2 text-sm text-red-400 hover:bg-red-50 hover:text-red-600"
                title="Maßnahme entfernen"
              >
                ✕
              </button>
            </div>
          ))}
          <button
            type="button"
            onClick={() => set('massnahmen', [...massnahmen, ''])}
            className="text-xs font-medium text-purple-600 hover:underline"
          >
            + Maßnahme hinzufügen
          </button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-xs font-medium text-gray-600">Laufzeit (Monate)</label>
          <input
            type="number"
            value={wert.laufzeit_monate ?? ''}
            onChange={(e) => set('laufzeit_monate', zuZahl(e.target.value))}
            placeholder="z. B. 12"
            className={inputClass}
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-gray-600">Geschätztes Budget (€)</label>
          <input
            type="number"
            value={wert.budget_schaetzung ?? ''}
            onChange={(e) => set('budget_schaetzung', zuZahl(e.target.value))}
            placeholder="z. B. 25000"
            className={inputClass}
          />
        </div>
      </div>
    </div>
  )
}