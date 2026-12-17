"""Einmalige Re-Normierung der Förderarten auf das geteilte Set (Auffälligkeit 2).

Hintergrund: Bis zur Vereinheitlichung (utils/taxonomie.py · FOERDERARTEN) liefen zwei
Vokabulare auseinander — die Extraktion schrieb foerderarten zudem UNNORMIERT in die DB.
Dieses Skript faltet den Bestand auf das kanonische 7er-Set (z. B. "Preis"→"Preisgelder")
und verwirft unzuordenbare Freitext-Werte.

Betroffen sind zwei Tabellen:
  - foerderprogramme.foerderarten  (Korpus-Seite — was ein Programm bietet)
  - suchprofile.foerderarten        (Such-Seite — wonach gesucht wird, nullable)

Idempotent. Dry-Run ist Standard; Schreiben nur mit --apply.

    python -m scripts.normalisiere_foerderarten           # Vorschau
    python -m scripts.normalisiere_foerderarten --apply   # schreiben
"""
import argparse
import logging
from collections import Counter

from sqlalchemy import select

from db.models import Foerderprogramm, Suchprofil
from db.session import SessionLocal
from utils.taxonomie import normalisiere_foerderarten

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)


def _verarbeite(objekte: list, label: str, apply: bool) -> int:
    """Normiert das foerderarten-Feld jeder Entität; gibt Anzahl Änderungen zurück."""
    geaendert = 0
    verworfen: Counter[str] = Counter()   # Werte, die keiner Kategorie zugeordnet werden konnten
    gefaltet: Counter[str] = Counter()     # Synonym-Faltungen (z. B. "Preis"→"Preisgelder")

    for obj in objekte:
        alt = list(obj.foerderarten or [])
        neu = normalisiere_foerderarten(alt)
        if neu == alt:
            continue
        geaendert += 1
        if apply:
            obj.foerderarten = neu
        # Buchführung für die Vorschau: was wurde verworfen, was gefaltet?
        for wert in alt:
            normiert = normalisiere_foerderarten([wert])
            if not normiert:
                verworfen[wert] += 1
            elif normiert[0] != wert:
                gefaltet[f"{wert} → {normiert[0]}"] += 1

    log.info("\n[%s] %d von %d Einträgen %s.",
             label, geaendert, len(objekte),
             "aktualisiert" if apply else "würden geändert")
    if gefaltet:
        log.info("  Synonym-Faltungen:")
        for eintrag, n in gefaltet.most_common():
            log.info("    %-40s (%dx)", eintrag, n)
    if verworfen:
        log.info("  Verworfen (keiner Kategorie zuordenbar):")
        for wert, n in verworfen.most_common():
            log.info("    %-40s (%dx)", wert, n)
    return geaendert


def main(apply: bool) -> None:
    with SessionLocal() as db:
        programme = db.execute(select(Foerderprogramm)).scalars().all()
        suchprofile = db.execute(select(Suchprofil)).scalars().all()

        _verarbeite(programme, "foerderprogramme", apply)
        _verarbeite(suchprofile, "suchprofile", apply)

        if apply:
            db.commit()
            log.info("\n✓ Änderungen committet.")
        else:
            log.info("\nVorschau — nichts geschrieben. Mit --apply ausführen zum Schreiben.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Änderungen tatsächlich schreiben")
    args = parser.parse_args()
    main(apply=args.apply)