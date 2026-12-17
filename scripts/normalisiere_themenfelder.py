"""Einmalige/idempotente Re-Normierung der Themenfelder auf die kontrollierte Taxonomie.

Bildet Themenfelder über utils.taxonomie.normalisiere_themenfelder() auf das kanonische
Set ab (aktuell 14 DSEE-Bereiche). Anlass 2026-06-15: Zwei DSEE-Bereiche tragen ein Komma
im Namen ("Kultur, Medien und Musik" / "Umwelt-/Naturschutz, Klimaschutz und Tierschutz");
der Komma-CSV-Split im Crawler hatte sie in vier Einzelwerte zerrissen (Set 16 statt 14).
Die _SYNONYME falten die Fragmente jetzt auf die Kombiwerte — dieses Skript zieht den
Bestand nach.

Betroffene Tabellen (alle mit themenfeld-Feld):
  - foerderprogramme.themenfelder   (+ beschreibung_embedding wird genullt, s. u.)
  - suchprofile.themenfelder
  - organisations.themenfelder

Embedding-Nachzug: themenfelder fließen in _build_embedding_text (ki_pipeline/run.py)
mit ein. Wird ein foerderprogramm geändert, setzt das Skript beschreibung_embedding=NULL
— Stufe 3 (`python -m ki_pipeline.run`) berechnet es lokal via bge-m3 neu (kostenlos).

Idempotent. Dry-Run ist Standard; Schreiben nur mit --apply.

    python -m scripts.normalisiere_themenfelder           # Vorschau
    python -m scripts.normalisiere_themenfelder --apply   # schreiben
"""
import argparse
import logging
from collections import Counter

from sqlalchemy import select

from db.models import Foerderprogramm, Organisation, Suchprofil
from db.session import SessionLocal
from utils.taxonomie import normalisiere_themenfelder

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)


def _verarbeite(objekte: list, label: str, apply: bool, null_embedding: bool) -> int:
    """Faltet themenfelder jeder Entität. Gibt die Zahl der genullten Embeddings zurück."""
    geaendert = 0
    embeddings_genullt = 0
    faltungen: Counter[str] = Counter()
    verworfen: Counter[str] = Counter()

    for obj in objekte:
        alt = list(obj.themenfelder or [])
        neu = normalisiere_themenfelder(alt)
        if neu == alt:
            continue
        geaendert += 1
        if apply:
            obj.themenfelder = neu
            if null_embedding:
                obj.beschreibung_embedding = None
        if null_embedding:
            embeddings_genullt += 1

        for wert in alt:  # Buchführung für die Vorschau
            normiert = normalisiere_themenfelder([wert])
            if not normiert:
                verworfen[wert] += 1
            elif normiert[0] != wert:
                faltungen[f"{wert} → {normiert[0]}"] += 1

    log.info("\n[%s] %d von %d Einträgen %s.",
             label, geaendert, len(objekte),
             "aktualisiert" if apply else "würden geändert")
    if null_embedding and embeddings_genullt:
        log.info("  → %d beschreibung_embedding %s NULL (Stufe-3-Neuberechnung nötig).",
                 embeddings_genullt, "auf" if apply else "würden auf")
    if faltungen:
        log.info("  Faltungen:")
        for eintrag, n in faltungen.most_common():
            log.info("    %-60s (%dx)", eintrag, n)
    if verworfen:
        log.info("  Verworfen (keiner Kategorie zuordenbar):")
        for wert, n in verworfen.most_common():
            log.info("    %-60s (%dx)", wert, n)
    return embeddings_genullt


def main(apply: bool) -> None:
    with SessionLocal() as db:
        programme = db.execute(select(Foerderprogramm)).scalars().all()
        suchprofile = db.execute(select(Suchprofil)).scalars().all()
        organisationen = db.execute(select(Organisation)).scalars().all()

        genullt = _verarbeite(programme, "foerderprogramme", apply, null_embedding=True)
        _verarbeite(suchprofile, "suchprofile", apply, null_embedding=False)
        _verarbeite(organisationen, "organisations", apply, null_embedding=False)

        if apply:
            db.commit()
            log.info("\n✓ Änderungen committet.")
            if genullt:
                log.info("Nächster Schritt: python -m ki_pipeline.run  (Stufe 3 berechnet %d Embeddings neu).", genullt)
        else:
            log.info("\nVorschau — nichts geschrieben. Mit --apply ausführen zum Schreiben.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Änderungen tatsächlich schreiben")
    args = parser.parse_args()
    main(apply=args.apply)