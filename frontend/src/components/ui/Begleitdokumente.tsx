/**
 * Zeigt das Feld `begleitdokumente` lesbar an — statt als JSON-Klumpen.
 *
 * Der Inhalt ist je nach Herkunft verschieden: Crawler-Datensätze legen dort ihre Rohfelder ab
 * (`extra`), kuratierte Datensätze die belegten Abschnitte, Belege und Kurations-Metadaten
 * (D-21). Darum drei Ebenen: bekannte Strukturen bekommen eine eigene Darstellung, alles
 * Übrige rendert `Wert` rekursiv, und nur wirklich Unbekanntes landet noch als JSON.
 */

/** Schlüssel mit eigener Darstellung — sie erscheinen nicht noch einmal in der Restliste. */
const EIGENE_DARSTELLUNG = ['abschnitte', 'belege', 'antragsseite', 'quelldatei']

/**
 * Abschnitte, die nicht angezeigt werden: „Belege" steht strukturiert weiter unten, das
 * „Prüfprotokoll" ist eine leere Tabelle für die Gegenprüfung des Fachbereichs und als
 * Markdown-Text in der Oberfläche nur Rauschen.
 */
const ABSCHNITTE_AUSGEBLENDET = ['Belege', 'Prüfprotokoll']

type Beleg = { kuerzel?: string; quelle?: string; url?: string; abgerufen?: string }

function istBelegListe(wert: unknown): wert is Beleg[] {
  return (
    Array.isArray(wert) &&
    wert.length > 0 &&
    wert.every((e) => typeof e === 'object' && e !== null && ('quelle' in e || 'url' in e))
  )
}

function Link({ url, text }: { url: string; text?: string }) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      className="break-all text-blue-600 hover:underline"
    >
      {text ?? url}
    </a>
  )
}

/** Rekursiver Renderer für beliebige JSON-Werte. */
function Wert({ wert }: { wert: unknown }) {
  if (wert === null || wert === undefined) return <span className="text-gray-400">—</span>

  if (typeof wert === 'string') {
    return wert.startsWith('http') ? <Link url={wert} /> : <span className="whitespace-pre-line">{wert}</span>
  }
  if (typeof wert === 'number' || typeof wert === 'boolean') return <>{String(wert)}</>

  if (Array.isArray(wert)) {
    if (wert.length === 0) return <span className="text-gray-400">—</span>
    if (wert.every((e) => typeof e === 'string')) {
      return (
        <ul className="list-disc space-y-0.5 pl-5">
          {(wert as string[]).map((e, i) => (
            <li key={i}>{e.startsWith('http') ? <Link url={e} /> : e}</li>
          ))}
        </ul>
      )
    }
    return (
      <ul className="space-y-2">
        {wert.map((e, i) => (
          <li key={i}>
            <Wert wert={e} />
          </li>
        ))}
      </ul>
    )
  }

  if (typeof wert === 'object') {
    return (
      <dl className="space-y-1">
        {Object.entries(wert as Record<string, unknown>).map(([k, v]) => (
          <div key={k} className="flex gap-2">
            <dt className="shrink-0 text-xs text-gray-400">{k.replace(/_/g, ' ')}:</dt>
            <dd className="min-w-0 text-gray-700">
              <Wert wert={v} />
            </dd>
          </div>
        ))}
      </dl>
    )
  }

  return <code className="text-xs">{JSON.stringify(wert)}</code>
}

function Abschnitte({ abschnitte }: { abschnitte: Record<string, string> }) {
  const eintraege = Object.entries(abschnitte).filter(
    ([titel, text]) => text.trim().length > 0 && !ABSCHNITTE_AUSGEBLENDET.includes(titel),
  )
  if (eintraege.length === 0) return null

  return (
    <div className="rounded-lg border border-gray-200 bg-white p-5">
      <h3 className="mb-1 text-base font-semibold text-gray-900">Kuratierte Angaben</h3>
      <p className="mb-4 text-xs text-gray-400">
        Aus den Ursprungsquellen belegt; die Kürzel in eckigen Klammern verweisen auf die Belege.
      </p>
      <div className="space-y-4">
        {eintraege.map(([titel, text]) => (
          <section key={titel}>
            <h4 className="text-sm font-semibold text-gray-800">{titel}</h4>
            <p className="mt-1 whitespace-pre-line text-sm leading-relaxed text-gray-700">{text}</p>
          </section>
        ))}
      </div>
    </div>
  )
}

function Belege({ belege }: { belege: Beleg[] }) {
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-5">
      <h3 className="mb-3 text-base font-semibold text-gray-900">Belege</h3>
      <ul className="space-y-2 text-sm">
        {belege.map((b, i) => (
          <li key={i} className="flex gap-2">
            {b.kuerzel && (
              <span className="shrink-0 rounded bg-gray-100 px-1.5 py-0.5 text-xs font-medium text-gray-600">
                {b.kuerzel}
              </span>
            )}
            <span className="min-w-0 text-gray-700">
              {b.quelle}
              {b.url && (
                <>
                  {' — '}
                  <Link url={b.url} text="Quelle öffnen" />
                </>
              )}
              {b.abgerufen && <span className="ml-1 text-xs text-gray-400">abgerufen {b.abgerufen}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function Begleitdokumente({ daten }: { daten: Record<string, unknown> | null }) {
  if (!daten) return null

  const abschnitte = daten.abschnitte as Record<string, string> | undefined
  const belege = daten.belege
  const rest = Object.entries(daten).filter(
    ([k, v]) => !EIGENE_DARSTELLUNG.includes(k) && v !== null && v !== undefined,
  )

  if (!abschnitte && !belege && rest.length === 0) return null

  return (
    <>
      {abschnitte && Object.keys(abschnitte).length > 0 && <Abschnitte abschnitte={abschnitte} />}
      {istBelegListe(belege) && <Belege belege={belege} />}
      {rest.length > 0 && (
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <h3 className="mb-3 text-base font-semibold text-gray-900">Weitere Informationen</h3>
          <dl className="space-y-3 text-sm">
            {rest.map(([schluessel, wert]) => (
              <div key={schluessel}>
                <dt className="text-xs text-gray-400 capitalize">{schluessel.replace(/_/g, ' ')}</dt>
                <dd className="mt-0.5 text-gray-700">
                  <Wert wert={wert} />
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </>
  )
}
