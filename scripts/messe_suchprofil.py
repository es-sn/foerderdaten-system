"""Laufzeitmessung der Suchprofil-Ableitung (B-28) — kalt und warm, nur Ollama, ohne Claude und DB.

Zwei Schritte, weil der GEX45 ohne Altdaten startet (E-16):

1. **export** auf dem Entwicklungsrechner: liest die Referenzanfragen samt Organisation aus der DB
   und schreibt sie in eine JSON-Datei — genau die Felder, die die Suchprofil-Ableitung nutzt.
       .venv\\Scripts\\python.exe scripts\\messe_suchprofil.py export --ausgabe %TEMP%\\b28_faelle.json

   ⚠️ Die Datei enthält echte Anfragedaten: nicht ins Repo legen, nach der Messung löschen.

2. **messen** auf dem Server im Backend-Container (Ollama-URL und Modell aus `api/config.py`):
       scp %TEMP%\\b28_faelle.json <admin>@<server>:/tmp/
       docker cp /tmp/b28_faelle.json foerder_backend:/tmp/
       docker compose exec backend python scripts/messe_suchprofil.py messen --eingabe /tmp/b28_faelle.json

Messprotokoll wie am 2026-09-21: erst jeden Fall **kalt** (Modell vorher entladen), dann alle Fälle
nacheinander **warm** (Modell geladen; aus dem Cache kommt nur der feste Prompt-Teil des
vorherigen, anderen Falls). Gesendet wird derselbe Prompt wie in `api/ki_suchprofil._via_ollama`.
"""
import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx  # noqa: E402

from api.config import settings as api_settings  # noqa: E402
from api.ki_suchprofil import (  # noqa: E402
    _SYSTEM_PROMPT,
    _baue_prompt,
    _berechne_gesamt_konfidenz,
    _normalisiere,
)

logger = logging.getLogger(__name__)

# Referenzfälle der Messungen vom 2026-09-20/21 (drei Vereinsanfragen) im Entwicklungsbestand; IDs nur dort gültig
REFERENZ_ANFRAGEN = (
    "5afe01b1-764a-4f8f-a7a6-1e6708039a4b",
    "efac69aa-9468-41bf-9dd8-e9b832c98266",
    "38d2aece-44b6-4e7c-ae8b-5fd3bd2c0d6f",
)
_NS = 1_000_000_000


def kennzahlen(antwort: dict) -> dict:
    """Rechnet die Zeitfelder einer Ollama-Antwort (Nanosekunden) in Sekunden und Token/s um."""
    def sek(feld: str) -> float:
        return round((antwort.get(feld) or 0) / _NS, 1)

    def rate(anzahl: str, dauer: str) -> float | None:
        d = antwort.get(dauer) or 0
        return round(antwort.get(anzahl, 0) / (d / _NS), 1) if d else None

    return {
        "gesamt_s": sek("total_duration"),
        "laden_s": sek("load_duration"),
        "prompt_tok": antwort.get("prompt_eval_count", 0),
        "prompt_s": sek("prompt_eval_duration"),
        "prompt_tok_s": rate("prompt_eval_count", "prompt_eval_duration"),
        "ausgabe_tok": antwort.get("eval_count", 0),
        "ausgabe_s": sek("eval_duration"),
        "ausgabe_tok_s": rate("eval_count", "eval_duration"),
    }


def _export(ausgabe: Path, anfrage_ids: list[str]) -> int:
    from api.routers.suchprofile import _vorqualifizierte_themenfelder
    from db.models import Anfrage, Organisation
    from db.session import SessionLocal

    faelle = []
    with SessionLocal() as db:
        for aid in anfrage_ids:
            a = db.get(Anfrage, aid)
            if a is None:
                logger.error("Anfrage %s nicht gefunden", aid)
                return 1
            o = db.get(Organisation, a.organisations_id) if a.organisations_id else None
            faelle.append({
                "anfrage": {
                    "anliegen_freitext": a.anliegen_freitext,
                    "projektidee_freitext": a.projektidee_freitext,
                    "projektidee": a.projektidee,
                    "gewuenschter_betrag": float(a.gewuenschter_betrag) if a.gewuenschter_betrag else None,
                    "foerderart_wunsch": list(a.foerderart_wunsch or []),
                    "vorqualifizierung_themenfelder": _vorqualifizierte_themenfelder(a.ki_einschaetzung),
                },
                "org": None if o is None else {
                    "name": o.name,
                    "rechtsform": o.rechtsform,
                    "region": o.region,
                    "themenfelder": list(o.themenfelder or []),
                    "zielgruppen": list(o.zielgruppen or []),
                    "kurzbeschreibung": o.kurzbeschreibung,
                },
                "kennung": (o.name if o else str(a.id))[:40],
            })
    ausgabe.write_text(json.dumps(faelle, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"{len(faelle)} Fälle nach {ausgabe} geschrieben — echte Anfragedaten, nach der Messung löschen.")
    return 0


def _rufe(client: httpx.Client, modell: str, prompt: str | None, keep_alive: str | int) -> dict:
    body: dict = {"model": modell, "keep_alive": keep_alive, "stream": False}
    if prompt is not None:
        body |= {"prompt": f"{_SYSTEM_PROMPT}\n\n{prompt}", "format": "json"}
    resp = client.post(f"{api_settings.ollama_base_url}/api/generate", json=body)
    resp.raise_for_status()
    return resp.json()


def _ein_lauf(client: httpx.Client, modell: str, fall: dict, zustand: str) -> dict:
    antwort = _rufe(client, modell, _baue_prompt(fall["anfrage"], fall["org"]), "5m")
    try:
        konfidenz = _berechne_gesamt_konfidenz(_normalisiere(json.loads(antwort.get("response", ""))))
    except json.JSONDecodeError:
        logger.warning("%s: Antwort ist kein gültiges JSON", fall["kennung"])
        konfidenz = None
    return {"fall": fall["kennung"], "zustand": zustand, **kennzahlen(antwort), "konfidenz": konfidenz}


def _messen(eingabe: Path) -> int:
    faelle = json.loads(eingabe.read_text(encoding="utf-8"))
    modell = api_settings.suchprofil_model
    ergebnisse = []
    with httpx.Client(timeout=900) as client:
        for fall in faelle:
            _rufe(client, modell, None, 0)  # Modell entladen → kalter Start
            ergebnisse.append(_ein_lauf(client, modell, fall, "kalt"))
        for fall in faelle:
            ergebnisse.append(_ein_lauf(client, modell, fall, "warm"))

    print(f"Modell {modell}, Ollama {api_settings.ollama_base_url}, Timeout heute {api_settings.suchprofil_timeout} s")
    kopf = ("fall", "zustand", "gesamt_s", "laden_s", "prompt_tok", "prompt_s", "prompt_tok_s",
            "ausgabe_tok", "ausgabe_s", "ausgabe_tok_s", "konfidenz")
    print(" | ".join(kopf))
    for e in ergebnisse:
        print(" | ".join(str(e[k]) for k in kopf))
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Laufzeitmessung Suchprofil-Ableitung (B-28)")
    sub = p.add_subparsers(dest="befehl", required=True)
    ex = sub.add_parser("export", help="Referenzfälle aus der DB in eine JSON-Datei schreiben")
    ex.add_argument("--ausgabe", type=Path, required=True)
    ex.add_argument("--anfrage-id", nargs="+", default=list(REFERENZ_ANFRAGEN))
    me = sub.add_parser("messen", help="Fälle kalt und warm gegen Ollama messen")
    me.add_argument("--eingabe", type=Path, required=True)
    args = p.parse_args(argv)
    if args.befehl == "export":
        return _export(args.ausgabe, args.anfrage_id)
    return _messen(args.eingabe)


if __name__ == "__main__":
    sys.exit(main())
