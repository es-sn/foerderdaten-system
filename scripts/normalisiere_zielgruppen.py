"""Einmalige Re-Normierung der Förderprogramm-Zielgruppen (Fix C-Härtung).

Faltet Synonyme auf kanonische Werte (z. B. "Sportvereine"→"Vereine",
"Kindern und Jugendlichen"→"Kinder und Jugendliche") und verwirft Freitext-Sätze
(>60 Zeichen). Unbekannte Demografie-Werte bleiben erhalten.

Idempotent. Dry-Run ist Standard; Schreiben nur mit --apply.

    python -m scripts.normalisiere_zielgruppen           # Vorschau
    python -m scripts.normalisiere_zielgruppen --apply   # schreiben
"""
import argparse
import logging

from sqlalchemy import select

from db.models import Foerderprogramm
from db.session import SessionLocal
from utils.taxonomie import ANTRAGSBERECHTIGTE_SET, normalisiere_zielgruppen

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)


def main(apply: bool) -> None:
    geaendert = 0
    org_typ = 0          # nennt mind. einen Antragsberechtigten-Typ → filterrelevant
    nur_demografie = 0   # nur Demografie/leer → wird NIE nach Rechtsform gefiltert

    with SessionLocal() as db:
        programme = db.execute(select(Foerderprogramm)).scalars().all()
        gesamt = len(programme)

        for prog in programme:
            alt = list(prog.zielgruppen or [])
            neu = normalisiere_zielgruppen(alt)
            if neu != alt:
                geaendert += 1
                if apply:
                    prog.zielgruppen = neu
            if set(neu) & ANTRAGSBERECHTIGTE_SET:
                org_typ += 1
            else:
                nur_demografie += 1

        if apply:
            db.commit()
            log.info("✓ %d von %d Programmen aktualisiert (committet).", geaendert, gesamt)
        else:
            log.info("Vorschau: %d von %d Programmen würden geändert.", geaendert, gesamt)

    log.info(
        "\nNach Normierung: %d Programme nennen einen Org-Typ (filterrelevant), "
        "%d nur Demografie/leer (nie nach Rechtsform gefiltert).",
        org_typ, nur_demografie,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Änderungen tatsächlich schreiben")
    args = parser.parse_args()
    main(apply=args.apply)