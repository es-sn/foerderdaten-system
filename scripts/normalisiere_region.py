"""Einmalige Re-Normierung der Förderprogramm-Regionen (D-11 Zweig 1).

Faltet die Schreibweise auf REGIONEN ("Bundesweit"→"bundesweit") und "Deutschland"/"Germany"
auf "bundesweit". Taxonomiefremde Werte (europaweit, Städte) bleiben unverändert — deren
Behandlung ist nicht entschieden (D-11 Zweig 2).

`inhalts_hash` bleibt unangetastet: Der db_writer hasht die Rohwerte des Crawlers, nicht den
gespeicherten Wert. Der nächste Lauf erkennt die Datensätze deshalb weiterhin als unverändert
und setzt weder Vorfilter-Urteil noch Embedding zurück.

Idempotent. Dry-Run ist Standard; Schreiben nur mit --apply.

    python -m scripts.normalisiere_region           # Vorschau
    python -m scripts.normalisiere_region --apply   # schreiben
"""
import argparse
import logging
from collections import Counter

from sqlalchemy import select

from db.models import Foerderprogramm
from db.session import SessionLocal
from utils.taxonomie import REGIONEN_SET, normalisiere_region

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)


def main(apply: bool) -> None:
    geaendert = 0
    faltungen: Counter[str] = Counter()
    taxonomiefremd: Counter[str] = Counter()

    with SessionLocal() as db:
        programme = db.execute(select(Foerderprogramm)).scalars().all()
        gesamt = len(programme)

        for prog in programme:
            alt = list(prog.region or [])
            neu = normalisiere_region(alt)
            if neu != alt:
                geaendert += 1
                faltungen.update(w for w in alt if w not in neu)
                if apply:
                    prog.region = neu
            taxonomiefremd.update(w for w in neu if w not in REGIONEN_SET)

        if apply:
            db.commit()
            log.info("✓ %d von %d Programmen aktualisiert (committet).", geaendert, gesamt)
        else:
            log.info("Vorschau: %d von %d Programmen würden geändert.", geaendert, gesamt)

    log.info("Gefaltete Werte: %s", dict(faltungen))
    log.info(
        "Unverändert taxonomiefremd (D-11 Zweig 2): %d Werte in %d Nennungen.",
        len(taxonomiefremd), sum(taxonomiefremd.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Änderungen tatsächlich schreiben")
    args = parser.parse_args()
    main(apply=args.apply)
