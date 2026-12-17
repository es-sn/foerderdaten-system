"""CLI-Einstiegspunkt für die KI-Pipeline.

Verwendung:
  python -m ki_pipeline.run --stufe 1
  python -m ki_pipeline.run --stufe 1 --limit 10
  python -m ki_pipeline.run --stufe 2
  python -m ki_pipeline.run --stufe 2 --limit 10 --verbose
  python -m ki_pipeline.run --stufe 2 --source sab          # nur Programme einer Quelle
  python -m ki_pipeline.run --stufe 3
  python -m ki_pipeline.run --stufe 3 --limit 50
"""
import argparse
import logging
import time
import uuid

from sqlalchemy import and_, or_

from decimal import Decimal

from ki_pipeline.config import KIPipelineSettings
from ki_pipeline.embedding import EmbeddingResult, erzeuge_embedding
from ki_pipeline.extraktion import (
    ClaudeFallbackNichtVerfuegbar,
    ExtraktionErgebnis,
    extrahiere_programm,
)
from ki_pipeline.vorfilter import VorfilterErgebnis, check_relevance
from crawler.config import CrawlerSettings
from crawler.registry import CRAWLERS
from db.models import Foerderprogramm, Quelle
from db.session import SessionLocal


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="KI-Extraktions-Pipeline")
    parser.add_argument(
        "--stufe",
        type=int,
        choices=[1, 2, 3],
        required=True,
        help="Pipeline-Stufe: 1 = Vorfilter, 2 = Extraktion (inkl. Vorfilter), 3 = Embedding",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximale Anzahl zu verarbeitender Programme (Standard: alle)",
    )
    parser.add_argument(
        "--source",
        nargs="+",
        default=None,
        help=(
            "Nur Programme dieser Quelle(n) verarbeiten — Registry-Schlüssel wie beim Crawler "
            "(z. B. deutsches_hilfswerk). Standard: alle Quellen."
        ),
    )
    parser.add_argument("--verbose", action="store_true", help="Debug-Logging")
    return parser.parse_args()


def _resolve_quellen_ids(sources: list[str] | None) -> list[uuid.UUID] | None:
    """Übersetzt Registry-Schlüssel (--source) in Quellen-IDs für den DB-Filter.

    Der Crawler-Registry-Schlüssel (z. B. „deutsches_hilfswerk") wird über den jeweiligen
    Crawler auf seinen `quelle_info.name` abgebildet — denselben Namen schreibt db_writer in
    die Tabelle `quellen`. So bleibt das --source-Vokabular identisch zum Crawler-CLI.
    None → kein Filter (alle Quellen).
    """
    if not sources:
        return None
    unbekannt = [s for s in sources if s not in CRAWLERS]
    if unbekannt:
        raise SystemExit(
            f"Unbekannte Quelle(n): {', '.join(unbekannt)}. "
            f"Verfügbar: {', '.join(sorted(CRAWLERS))}"
        )
    crawler_settings = CrawlerSettings()
    namen = {CRAWLERS[s](crawler_settings).quelle_info.name for s in sources}
    with SessionLocal() as db:
        ids = [q.id for q in db.query(Quelle.id).filter(Quelle.name.in_(namen)).all()]
    if not ids:
        raise SystemExit(
            f"Keine Quelle in der DB gefunden für: {', '.join(sources)} "
            f"(Namen: {', '.join(namen)}). Crawler zuerst laufen lassen?"
        )
    return ids


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


def _filter_quellen(query, quellen_ids: list[uuid.UUID] | None):
    """Schränkt eine Programm-Query optional auf bestimmte Quellen ein (--source)."""
    if quellen_ids:
        query = query.filter(Foerderprogramm.quellen_id.in_(quellen_ids))
    return query


def _load_noch_nicht_vorgefilter(
    limit: int | None, quellen_ids: list[uuid.UUID] | None
) -> list[Foerderprogramm]:
    """Lädt aktive Programme die noch keinen Vorfilter-Durchlauf hatten."""
    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(
            and_(
                Foerderprogramm.vorfilter_relevant.is_(None),
                Foerderprogramm.url_aktiv.is_(True),
                Foerderprogramm.ersetzt_durch.is_(None),
            )
        )
        query = _filter_quellen(query, quellen_ids)
        if limit:
            query = query.limit(limit)
        records = query.all()
        db.expunge_all()
        return records


def _load_unverarbeitet(
    limit: int | None, quellen_ids: list[uuid.UUID] | None
) -> list[Foerderprogramm]:
    """Lädt aktive Programme ohne Extraktion, die vom Vorfilter als relevant eingestuft wurden."""
    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(
            and_(
                Foerderprogramm.konfidenz_score.is_(None),
                Foerderprogramm.url_aktiv.is_(True),
                Foerderprogramm.vorfilter_relevant.is_(True),
                Foerderprogramm.ersetzt_durch.is_(None),
                # Kuratiertes Wissen ist belegt und darf nicht von qwen überschrieben werden:
                # die Extraktion setzt foerderarten und zielgruppen bedingungslos neu (Z. 233-236),
                # und zielgruppen ist die Antragsberechtigten-Achse, die in Stufe 1 hart filtert.
                # Zweite Sicherung neben dem gesetzten konfidenz_score (vgl. db_writer Z. 105).
                Foerderprogramm.manuell_gepflegt.is_(False),
            )
        )
        query = _filter_quellen(query, quellen_ids)
        if limit:
            query = query.limit(limit)
        records = query.all()
        db.expunge_all()
        return records


def _load_ohne_embedding(
    limit: int | None, quellen_ids: list[uuid.UUID] | None
) -> list[Foerderprogramm]:
    """Lädt aktive Förderprogramme mit Beschreibung, aber ohne Embedding.

    Unabhängig vom Vorfilter (B-22): Was llama einmal verwirft, soll über die Vektorsuche noch
    auffindbar bleiben — die Engine rechnet dafür einen Malus statt eines Ausschlusses. Das
    Embedding ist lokal und kostenlos; die Extraktion (Stufe 2) bleibt an den Vorfilter gebunden.
    """
    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(
            and_(
                Foerderprogramm.beschreibung.isnot(None),
                # dense ODER sparse fehlt → neu rechnen. Das Backfill nach Einführung
                # der sparse-Spalte greift so automatisch alle Altbestände (dense da,
                # sparse NULL) und rechnet beide neu.
                or_(
                    Foerderprogramm.beschreibung_embedding.is_(None),
                    Foerderprogramm.beschreibung_sparse.is_(None),
                ),
                Foerderprogramm.url_aktiv.is_(True),
                # Ein ersetzter Datensatz taucht in keiner Vektorsuche mehr auf — nach jeder
                # Änderung seiner Quellseite neu zu embedden wäre verlorene Rechenzeit.
                Foerderprogramm.ersetzt_durch.is_(None),
            )
        )
        query = _filter_quellen(query, quellen_ids)
        if limit:
            query = query.limit(limit)
        records = query.all()
        db.expunge_all()
        return records


def _save_vorfilter(prog_id: uuid.UUID, relevant: bool) -> None:
    with SessionLocal() as db:
        prog = db.get(Foerderprogramm, prog_id)
        if prog is None:
            return
        prog.vorfilter_relevant = relevant
        db.commit()


def _run_stufe_1(
    settings: KIPipelineSettings, limit: int | None, quellen_ids: list[uuid.UUID] | None
) -> None:
    records = _load_noch_nicht_vorgefilter(limit, quellen_ids)
    total = len(records)
    logging.info("Zu prüfende Förderprogramme (vorfilter_relevant IS NULL): %s", total)

    relevant = 0
    nicht_relevant = 0
    start = time.perf_counter()

    for index, prog in enumerate(records, start=1):
        ergebnis: VorfilterErgebnis = check_relevance(
            titel=prog.name,
            beschreibung=prog.beschreibung,
            settings=settings,
            themenfelder=prog.themenfelder or [],
            zielgruppen=prog.zielgruppen or [],
            betrag_max=float(prog.betrag_max) if prog.betrag_max else None,
            frist=prog.frist,
        )
        _save_vorfilter(prog.id, ergebnis.relevant)

        status = "JA " if ergebnis.relevant else "NEIN"
        logging.info(
            "[%s/%s] %s | %s | %s",
            index, total, status, prog.name[:60], ergebnis.reason[:80],
        )

        if ergebnis.relevant:
            relevant += 1
        else:
            nicht_relevant += 1

    duration = time.perf_counter() - start
    logging.info("=" * 60)
    logging.info(
        "Vorfilter-Ergebnis: %s relevant | %s nicht relevant | %.1f s (%.1f s/Programm)",
        relevant, nicht_relevant, duration, duration / total if total else 0,
    )


def _save_extraktion(prog_id: uuid.UUID, ergebnis: ExtraktionErgebnis) -> None:
    with SessionLocal() as db:
        prog = db.get(Foerderprogramm, prog_id)
        if prog is None:
            return
        # qwen füllt nur LÜCKEN — kontrollierte Crawler-Felder (themenfelder aus DSEE-
        # Engagementbereiche, region, frist, betrag_max, antragsstatus) haben Vorrang und
        # werden NICHT überschrieben. So bleibt das Quell-Vokabular sauber (kein Freitext-Drift).
        if ergebnis.foerderarten:
            prog.foerderarten = ergebnis.foerderarten      # DSEE liefert nicht → qwen
        if ergebnis.zielgruppen:
            prog.zielgruppen = ergebnis.zielgruppen          # DSEE-Prosa → qwen strukturiert
        if ergebnis.betrag_min is not None:
            prog.betrag_min = ergebnis.betrag_min            # DSEE liefert nicht → qwen
        if not prog.themenfelder and ergebnis.themenfelder:
            prog.themenfelder = ergebnis.themenfelder        # nur falls Quelle nichts lieferte
        if not prog.region and ergebnis.region:
            prog.region = ergebnis.region
        if prog.betrag_max is None and ergebnis.betrag_max is not None:
            prog.betrag_max = ergebnis.betrag_max
        # A-05: Eigenanteil nur bei explizitem Beleg setzen (null = unbekannt), sonst einen
        # bestehenden Wert (z.B. aus dem gezielten Backfill) NICHT mit null überschreiben.
        if ergebnis.eigenanteil_erforderlich is not None:
            prog.eigenanteil_erforderlich = ergebnis.eigenanteil_erforderlich
            prog.eigenanteil_text = ergebnis.eigenanteil_text
            prog.eigenanteil_quote_prozent = ergebnis.eigenanteil_quote_prozent
        if prog.frist is None and ergebnis.frist is not None:
            prog.frist = ergebnis.frist
        # antragsstatus wird regelbasiert beim Crawl gesetzt (db_writer) — qwen rührt ihn nicht an.
        prog.konfidenz_score = ergebnis.konfidenz_score
        # KI-Felder geändert → beide Embeddings (dense + sparse) müssen neu berechnet werden
        prog.beschreibung_embedding = None
        prog.beschreibung_sparse = None
        if ergebnis.ki_anmerkung or ergebnis.via_fallback:
            existing = prog.begleitdokumente or {}
            prog.begleitdokumente = {
                **existing,
                "ki_anmerkung": ergebnis.ki_anmerkung,
                "via_claude_fallback": ergebnis.via_fallback,
            }
        db.commit()


def _run_stufe_2(
    settings: KIPipelineSettings, limit: int | None, quellen_ids: list[uuid.UUID] | None
) -> None:
    records = _load_unverarbeitet(limit, quellen_ids)
    total = len(records)
    logging.info("Zu verarbeitende Förderprogramme: %s", total)

    extrahiert = 0
    via_fallback = 0
    fehlgeschlagen = 0
    verschoben = 0
    start = time.perf_counter()

    for index, prog in enumerate(records, start=1):
        try:
            ergebnis = extrahiere_programm(
                titel=prog.name,
                foerdergeber=prog.foerdergeber,
                beschreibung=prog.beschreibung,
                settings=settings,
                foerderprogramm_id=prog.id,
                seitentext=prog.seitentext,
            )
        except ClaudeFallbackNichtVerfuegbar as exc:
            # Claude-Fallback war nötig, konnte aber nicht laufen (z. B. API-Limit). Nichts
            # speichern → konfidenz_score bleibt NULL → nächster Lauf versucht es erneut.
            logging.warning("[%s/%s] VERSCHOBEN | %s | %s", index, total, prog.name[:55], exc)
            verschoben += 1
            continue
        if ergebnis is None:
            logging.warning("[%s/%s] FEHLER | %s", index, total, prog.name[:55])
            fehlgeschlagen += 1
            continue

        _save_extraktion(prog.id, ergebnis)

        fallback_tag = " [Claude]" if ergebnis.via_fallback else ""
        logging.info(
            "[%s/%s] OK%s | %.2f | %s",
            index, total, fallback_tag, ergebnis.konfidenz_score, prog.name[:55],
        )
        extrahiert += 1
        if ergebnis.via_fallback:
            via_fallback += 1

    duration = time.perf_counter() - start
    logging.info("=" * 60)
    logging.info(
        "Extraktion: %s OK (%s via Claude) | %s verschoben | %s Fehler | %.1f s",
        extrahiert, via_fallback, verschoben, fehlgeschlagen, duration,
    )
    if verschoben:
        logging.warning(
            "%s Programm(e) wegen nicht verfügbarem Claude-Fallback verschoben — "
            "nach Behebung (z. B. Limit-Reset) Stufe 2 erneut laufen lassen.",
            verschoben,
        )


def _save_embedding(prog_id: uuid.UUID, result: EmbeddingResult) -> None:
    with SessionLocal() as db:
        prog = db.get(Foerderprogramm, prog_id)
        if prog is None:
            return
        prog.beschreibung_embedding = result.dense
        prog.beschreibung_sparse = result.sparse
        db.commit()


def _build_embedding_text(
    prog: Foerderprogramm, settings: KIPipelineSettings | None = None, mit_labels: bool = True
) -> str:
    """Baut den Text fürs Embedding: Name, KI-Felder, Beschreibung.

    D-19: Liegt ein Seitentext vor, kann er die Beschreibung ersetzen — immer
    ("seitentext_bevorzugt", bestandsweit verworfen) oder nur bei sehr kurzem Teaser
    ("seitentext_bei_duennem_teaser"). Anhängen war in jeder Messung die schlechteste Variante
    (Messung D-19, Themendatei nicht veröffentlicht).

    mit_labels=False lässt die Taxonomie-Labels weg — nur für die Messung in E-14 Maßnahme 8
    (`scripts/embedding_variante.py`): Identische Labels ziehen Programme im Vektorraum
    zusammen, unabhängig vom Inhalt (Review Befund 18).
    """
    settings = settings or KIPipelineSettings()
    parts: list[str] = [prog.name]
    ki_felder: list[str] = []
    if prog.foerderarten:
        ki_felder.extend(prog.foerderarten)
    if prog.themenfelder:
        ki_felder.extend(prog.themenfelder)
    if prog.zielgruppen:
        ki_felder.extend(prog.zielgruppen)
    if prog.region:
        ki_felder.extend(prog.region)
    if ki_felder and mit_labels:
        parts.append(", ".join(ki_felder))
    haupttext = prog.beschreibung
    if prog.seitentext:
        if settings.embedding_quelle == "seitentext_bevorzugt":
            haupttext = prog.seitentext
        elif (settings.embedding_quelle == "seitentext_bei_duennem_teaser"
              and len(prog.beschreibung or "") < settings.seitentext_ab_teaserlaenge):
            haupttext = prog.seitentext
    if haupttext:
        parts.append(haupttext)
    return "\n".join(parts)


def _run_stufe_3(
    settings: KIPipelineSettings, limit: int | None, quellen_ids: list[uuid.UUID] | None
) -> None:
    records = _load_ohne_embedding(limit, quellen_ids)
    total = len(records)
    logging.info("Programme ohne Embedding: %s", total)

    erfolgreich = 0
    fehlgeschlagen = 0
    start = time.perf_counter()

    for index, prog in enumerate(records, start=1):
        text = _build_embedding_text(prog)

        embedding = erzeuge_embedding(text, settings)
        if embedding is None:
            logging.warning("[%s/%s] FEHLER | %s", index, total, prog.name[:60])
            fehlgeschlagen += 1
            continue

        _save_embedding(prog.id, embedding)
        logging.info("[%s/%s] OK | %s", index, total, prog.name[:60])
        erfolgreich += 1

    duration = time.perf_counter() - start
    logging.info("=" * 60)
    logging.info(
        "Embedding: %s OK | %s Fehler | %.1f s (%.2f s/Programm)",
        erfolgreich, fehlgeschlagen, duration, duration / total if total else 0,
    )


def main() -> None:
    args = _parse_args()
    _setup_logging(args.verbose)

    settings = KIPipelineSettings()
    logging.info("Modell: %s | Ollama: %s", settings.vorfilter_model, settings.ollama_base_url)

    quellen_ids = _resolve_quellen_ids(args.source)
    if args.source:
        logging.info("Quellen-Filter aktiv: %s (%s Quelle[n])", ", ".join(args.source), len(quellen_ids))

    if args.stufe == 1:
        _run_stufe_1(settings, args.limit, quellen_ids)
    elif args.stufe == 2:
        _run_stufe_2(settings, args.limit, quellen_ids)
    elif args.stufe == 3:
        _run_stufe_3(settings, args.limit, quellen_ids)


if __name__ == "__main__":
    main()