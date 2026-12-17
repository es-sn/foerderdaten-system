import { Link } from 'react-router-dom'
import { useFall } from '../AnfrageWorkspace'

export function IdeeTab() {
  const { anfrage } = useFall()
  const idee = anfrage.projektidee
  const hatStruktur =
    idee && (idee.kurzbeschreibung || idee.massnahmen?.length || idee.wirkung || idee.zielgruppe)

  return (
    <div className="max-w-2xl">
      {hatStruktur ? (
        <div className="rounded-lg border border-purple-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2">
            <h2 className="text-base font-semibold text-gray-900">Projektidee</h2>
            <span className="rounded-full bg-purple-100 px-2 py-0.5 text-xs font-medium text-purple-700">
              ✨ geschärft
            </span>
            <Link
              to={`/anfragen/${anfrage.id}/bearbeiten`}
              className="ml-auto text-xs text-purple-600 hover:underline"
            >
              ✎ Bearbeiten
            </Link>
          </div>
          {idee!.projekttitel && (
            <p className="mb-2 text-sm font-semibold text-gray-900">{idee!.projekttitel}</p>
          )}
          <div className="space-y-3 text-sm">
            {idee!.kurzbeschreibung && (
              <p className="whitespace-pre-wrap text-gray-700">{idee!.kurzbeschreibung}</p>
            )}
            {idee!.zielgruppe && (
              <div>
                <p className="mb-0.5 text-xs font-medium uppercase tracking-wide text-gray-500">Zielgruppe</p>
                <p className="text-gray-800">{idee!.zielgruppe}</p>
              </div>
            )}
            {idee!.massnahmen && idee!.massnahmen.length > 0 && (
              <div>
                <p className="mb-1 text-xs font-medium uppercase tracking-wide text-gray-500">Maßnahmen</p>
                <ul className="list-disc space-y-0.5 pl-5 text-gray-800">
                  {idee!.massnahmen.map((m, i) => (
                    <li key={i}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
            {idee!.wirkung && (
              <div>
                <p className="mb-0.5 text-xs font-medium uppercase tracking-wide text-gray-500">Erwartete Wirkung</p>
                <p className="text-gray-800">{idee!.wirkung}</p>
              </div>
            )}
            {(idee!.laufzeit_monate || idee!.budget_schaetzung) && (
              <div className="flex flex-wrap gap-4 border-t border-gray-100 pt-2 text-xs text-gray-600">
                {idee!.laufzeit_monate ? (
                  <span>Laufzeit: <span className="font-medium text-gray-800">{idee!.laufzeit_monate} Monate</span></span>
                ) : null}
                {idee!.budget_schaetzung ? (
                  <span>Budget (geschätzt): <span className="font-medium text-gray-800">{Number(idee!.budget_schaetzung).toLocaleString('de-DE')} €</span></span>
                ) : null}
              </div>
            )}
          </div>
        </div>
      ) : anfrage.projektidee_freitext ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-base font-semibold text-gray-900">Projektidee</h2>
            <Link
              to={`/anfragen/${anfrage.id}/bearbeiten`}
              className="text-xs text-blue-600 hover:underline"
            >
              ✎ Bearbeiten
            </Link>
          </div>
          <p className="whitespace-pre-wrap text-sm text-gray-700">{anfrage.projektidee_freitext}</p>
        </div>
      ) : (
        <div className="rounded-md border border-dashed border-gray-300 p-8 text-center">
          <p className="mb-3 text-sm text-gray-500">
            Noch keine Projektidee erfasst. Aus einem vagen Impuls lässt sich eine förderfähige
            Projektbeschreibung schärfen (Titel, Zielgruppe, Maßnahmen, Wirkung, Budget).
          </p>
          <Link
            to={`/anfragen/${anfrage.id}/bearbeiten`}
            className="inline-block rounded-md bg-purple-600 px-4 py-2 text-sm font-medium text-white hover:bg-purple-700"
          >
            ✨ Projektidee schärfen
          </Link>
        </div>
      )}
    </div>
  )
}
