"""Füllt Themenfeld-Lücken aus den Seitentexten der Stufe 2c (D-19, Befund 3).

Themenfelder wirken auf Matching-Stufe 2 (Tag-Deckung). Die D-19-Stichprobe hat zweimal gezeigt,
dass Originalseiten fehlende Themenfelder liefern — das ist der einzige Gewinn aus den Seitentexten,
der die bestandsweite Messung überlebt hat (der Embedding-Weg ist verworfen).

Vorgehen je Programm: qwen extrahiert aus `beschreibung` + `seitentext`; die gefundenen Werte
werden mit den vorhandenen **vereinigt**, nie ersetzt.

Bewusste Festlegungen:
- **Vereinigung statt Überschreiben.** CLAUDE.md: Crawler-Themenfelder (DSEE-Engagementbereiche)
  haben Vorrang, qwen ist nur Lückenfüller. Ein zusätzlicher Wert kann den Tag-Score nicht
  verwässern, weil `_tag_deckung` seit B-07 durch die Suchprofil-Menge teilt, nicht durch die
  Vereinigungsmenge.
- **Nur qwen, kein Claude.** Kostenlos, dafür rund 4 Minuten je Programm auf der CPU — deshalb
  `--region` und `--limit`, damit das auf dem Laptop in Portionen läuft. Für den ganzen Bestand
  gehört der Lauf auf den GPU-Server.
- Neue Werte werden in `ki_herkunft.themenfelder` als KI-Ursprung markiert, und das Embedding wird
  zurückgesetzt (Themenfelder stehen im Embedding-Text).

    python -m scripts.themenfelder_aus_seitentext --region Sachsen              # Probelauf
    python -m scripts.themenfelder_aus_seitentext --region Sachsen --apply
"""
import argparse
import logging
from datetime import datetime

from sqlalchemy import and_, func, or_

from db.models import Foerderprogramm
from db.session import SessionLocal
from ki_pipeline.config import KIPipelineSettings
from ki_pipeline.extraktion import _extrahiere_via_ollama, konfidenz_aus_datensatz

logger = logging.getLogger(__name__)

_EXTRAKTION_TIMEOUT = 900
_SEITENTEXT_MAX_ZEICHEN = 2500   # wie Stufe 2b: darüber lief qwen auf der CPU in den Timeout


def _lade(region: str | None, limit: int | None, hoechstens: int) -> list[Foerderprogramm]:
    bedingungen = [
        Foerderprogramm.url_aktiv.is_(True),
        Foerderprogramm.ersetzt_durch.is_(None),
        Foerderprogramm.manuell_gepflegt.is_(False),
        Foerderprogramm.vorfilter_relevant.is_(True),
        Foerderprogramm.seitentext.isnot(None),
        or_(
            Foerderprogramm.themenfelder.is_(None),
            func.cardinality(Foerderprogramm.themenfelder) <= hoechstens,
        ),
    ]
    if region:
        bedingungen.append(Foerderprogramm.region.any(region))
    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(and_(*bedingungen)).order_by(Foerderprogramm.name)
        if limit:
            query = query.limit(limit)
        records = query.all()
        db.expunge_all()
        return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Themenfeld-Lücken aus Seitentexten füllen (D-19)")
    parser.add_argument("--region", default=None, help="nur Programme dieser Region, z. B. Sachsen")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--hoechstens", type=int, default=1,
                        help="nur Programme mit höchstens so vielen Themenfeldern (Standard: 1)")
    parser.add_argument("--apply", action="store_true", help="schreiben (ohne: nur berichten)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    settings = KIPipelineSettings(extraktion_timeout=_EXTRAKTION_TIMEOUT)
    kandidaten = _lade(args.region, args.limit, args.hoechstens)
    logger.info("%s Kandidaten (Region=%s, höchstens %s Themenfelder)",
                len(kandidaten), args.region or "alle", args.hoechstens)

    ergaenzt = unveraendert = fehler = 0
    for i, kandidat in enumerate(kandidaten, 1):
        volltext = f"{kandidat.beschreibung or ''}\n\n{kandidat.seitentext[:_SEITENTEXT_MAX_ZEICHEN]}"
        ergebnis = _extrahiere_via_ollama(kandidat.name, kandidat.foerdergeber or "", volltext, settings)
        if ergebnis is None:
            logger.warning("[%s/%s] FEHLER | %s", i, len(kandidaten), kandidat.name[:55])
            fehler += 1
            continue

        vorhanden = list(kandidat.themenfelder or [])
        neu = [t for t in ergebnis.themenfelder if t not in vorhanden]
        if not neu:
            logger.info("[%s/%s] nichts Neues (%s) | %s", i, len(kandidaten),
                        len(vorhanden), kandidat.name[:55])
            unveraendert += 1
            continue

        logger.info("[%s/%s] %s + %s | %s", i, len(kandidaten), vorhanden, neu, kandidat.name[:55])
        ergaenzt += 1
        if not args.apply:
            continue

        with SessionLocal() as db:
            prog = db.get(Foerderprogramm, kandidat.id)
            prog.themenfelder = vorhanden + neu
            prog.ki_herkunft = {
                **(prog.ki_herkunft or {}),
                "themenfelder": {
                    "ki_ursprung": True,
                    "manuell_bearbeitet": False,
                    "ki_zeitpunkt": datetime.now().isoformat(timespec="seconds"),
                    "konfidenz": None,
                    "ki_quelle": f"{settings.extraktion_model} (Seitentext, D-19)",
                },
            }
            prog.konfidenz_score = konfidenz_aus_datensatz(prog)
            # Themenfelder stehen im Embedding-Text → Stufe 3 muss neu rechnen.
            prog.beschreibung_embedding = None
            prog.beschreibung_sparse = None
            db.commit()

    logger.info("%s: %s ergänzt | %s unverändert | %s Fehler",
                "GESCHRIEBEN" if args.apply else "PROBELAUF", ergaenzt, unveraendert, fehler)


if __name__ == "__main__":
    main()
