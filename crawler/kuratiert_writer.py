"""Schreibweg für die kuratierten Markdown-Dateien (Issue D-21).

Warum nicht `crawler/db_writer.py`? Drei Gründe:

  1. **Das Schutzflag stünde im Weg.** `db_writer` überspringt jedes Programm mit
     `manuell_gepflegt = true` (Z. 105) — richtig gegenüber Web-Crawlern, aber der kuratierte
     Import muss seine eigenen Datensätze aktualisieren dürfen, sonst käme keine Korrektur an
     der Markdown-Datei je in der Datenbank an.
  2. **Mehr Felder.** Antragsstatus, Eigenanteil, `betrag_min`, `zuletzt_geprueft` und
     `ersetzt_durch` kennt kein Crawler-Record.
  3. **Kein regelbasierter Antragsstatus.** Der Status steht belegt in der Datei; ihn aus der
     Frist neu abzuleiten würde eine kuratierte Aussage durch eine Heuristik ersetzen.

Kollision mit vorhandenen Datensätzen: `quellen_url` ist unique, und der DiAS-Crawler benutzt
dieselben REVOSax-Adressen. Der Import **übernimmt** solche Datensätze (`quellen_id` umhängen)
statt neue anzulegen — so bleibt die `id` erhalten und Merklisten, Feedback und Gold-Set-
Verweise brechen nicht (Entscheidung D-21, Kollisionsfrage).
"""
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from crawler.base import QuelleInfo, RawRecord
from crawler.db_writer import get_or_create_quelle
from db.models import Foerderprogramm

log = logging.getLogger(__name__)


def _konfidenz(record: RawRecord, antragsstatus: str, betrag_min: Any) -> float:
    """Gleiche Gewichte wie `ki_pipeline.extraktion._berechne_konfidenz`.

    Kuratierte Datensätze brauchen einen Score, weil Stufe 2 nach `konfidenz_score IS NULL`
    auswählt — ohne Score liefe qwen über belegte Felder (siehe `ki_pipeline/run.py`).
    """
    score = 0.0
    if record.foerderarten:
        score += 0.20
    if record.themenfelder:
        score += 0.15
    if record.zielgruppen:
        score += 0.15
    if record.region:
        score += 0.15
    if antragsstatus != "unbekannt":
        score += 0.20
    if record.frist is not None or betrag_min is not None or record.betrag_max is not None:
        score += 0.15
    return round(score, 2)


def _uebertrage(prog: Foerderprogramm, record: RawRecord, db_felder: dict[str, Any], quellen_id) -> None:
    """Schreibt alle Felder der Markdown-Datei auf den Datensatz."""
    prog.quellen_id = quellen_id
    prog.name = record.titel
    prog.foerdergeber = record.foerdergeber
    prog.beschreibung = record.beschreibung
    prog.foerderarten = record.foerderarten
    prog.themenfelder = record.themenfelder
    prog.zielgruppen = record.zielgruppen
    prog.region = record.region
    prog.betrag_min = db_felder["betrag_min"]
    prog.betrag_max = record.betrag_max
    prog.frist = record.frist
    prog.antragsstatus = db_felder["antragsstatus"]
    prog.eigenanteil_erforderlich = db_felder["eigenanteil_erforderlich"]
    prog.eigenanteil_quote_prozent = db_felder["eigenanteil_quote_prozent"]
    prog.zuletzt_geprueft = db_felder["zuletzt_geprueft"]
    # `_db` trägt die Werte der typisierten Spalten und gehört nicht in die Begleitdokumente.
    prog.begleitdokumente = {k: v for k, v in record.extra.items() if k != "_db"}
    prog.inhalts_hash = db_felder["datei_hash"]
    prog.konfidenz_score = _konfidenz(record, db_felder["antragsstatus"], db_felder["betrag_min"])
    prog.manuell_gepflegt = True
    prog.url_aktiv = True
    # Der Mensch IST der Vorfilter — Stufe 1 läuft über kuratierte Programme nicht (wie AP-27).
    prog.vorfilter_relevant = True
    # Der kuratierte Datensatz vertritt andere, nie umgekehrt.
    prog.ersetzt_durch = None
    # Angebotstext geändert oder nicht: neu rechnen ist billig (bge lokal), falsch wäre teuer.
    prog.beschreibung_embedding = None
    prog.beschreibung_sparse = None


def _setze_ersetzt_durch(db: Session, prog: Foerderprogramm, urls: list[str]) -> int:
    """Blendet Sensor und bestätigte Dubletten aus, indem sie auf den kuratierten Satz zeigen.

    Bereits gesetzte Verweise bleiben stehen: bei Master + Teilen nennen mehrere Teil-Dateien
    denselben SAB-Sensor, und welcher Teil ihn vertritt, ist gleichgültig — Hauptsache der
    Sensor taucht im Matching nicht auf.
    """
    gesetzt = 0
    for url in urls:
        ziel = db.query(Foerderprogramm).filter_by(quellen_url=url).first()
        if ziel is None or ziel.id == prog.id or ziel.manuell_gepflegt:
            continue
        if ziel.ersetzt_durch is None:
            ziel.ersetzt_durch = prog.id
            gesetzt += 1
            log.info("ausgeblendet: %s (vertreten durch %s)", ziel.name[:60], prog.name[:60])
    return gesetzt


def write_kuratiert(
    db: Session, records: list[RawRecord], quelle_info: QuelleInfo,
) -> tuple[int, int, int, int]:
    """Schreibt die kuratierten Datensätze. Rückgabe wie `db_writer.write_records`.

    Returns:
        (neu, aktualisiert, unverändert, inaktiv_markiert)
    """
    quelle = get_or_create_quelle(db, quelle_info)
    now = datetime.now(tz=timezone.utc)
    inserted = updated = skipped = ersetzt = 0

    for record in records:
        db_felder = record.extra["_db"]
        existing: Foerderprogramm | None = (
            db.query(Foerderprogramm).filter_by(quellen_url=record.quellen_url).first()
        )

        if existing is None:
            prog = Foerderprogramm(quellen_url=record.quellen_url, name=record.titel,
                                   foerdergeber=record.foerdergeber)
            _uebertrage(prog, record, db_felder, quelle.id)
            prog.letzter_crawl = now
            db.add(prog)
            db.flush()          # id wird für ersetzt_durch gebraucht
            inserted += 1
        elif existing.inhalts_hash != db_felder["datei_hash"] or not existing.manuell_gepflegt:
            if existing.quellen_id != quelle.id:
                log.info("übernommen von %s: %s", existing.quellen_id, record.quellen_url)
            _uebertrage(existing, record, db_felder, quelle.id)
            existing.letzter_crawl = now
            prog = existing
            updated += 1
        else:
            existing.url_aktiv = True
            prog = existing
            skipped += 1

        ersetzt += _setze_ersetzt_durch(db, prog, db_felder["vertritt_urls"])

    # Gelöschte Markdown-Datei → Datensatz stilllegen, nicht löschen (wie bei den Web-Crawlern).
    aktuelle_urls = {r.quellen_url for r in records}
    inaktiv_markiert = 0
    for prog in db.query(Foerderprogramm).filter_by(quellen_id=quelle.id).all():
        if prog.quellen_url not in aktuelle_urls and prog.url_aktiv:
            prog.url_aktiv = False
            inaktiv_markiert += 1
            log.info("Datei entfernt, Datensatz stillgelegt: %s", prog.name[:70])

    db.commit()
    log.info(
        "Kuratierter Import: %s neu | %s aktualisiert | %s unverändert | %s stillgelegt "
        "| %s Datensätze ausgeblendet",
        inserted, updated, skipped, inaktiv_markiert, ersetzt,
    )
    log.info("Embeddings fehlen noch — danach: python -m ki_pipeline.run --stufe 3")
    return inserted, updated, skipped, inaktiv_markiert
