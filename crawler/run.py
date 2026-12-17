"""CLI-Einstiegspunkt für den Crawler.

Verwendung:
  python -m crawler.run --source dsee
  python -m crawler.run --source all
  python -m crawler.run --source dsee sab --dry-run
  python -m crawler.run --list
"""
import argparse
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from crawler.config import CrawlerSettings
from crawler.db_writer import schliesse_abgelaufene
from crawler.registry import CRAWLERS
from db.session import SessionLocal
from utils.taxonomie import normalisiere_region


@dataclass
class _QuellenErgebnis:
    """Ergebnis eines einzelnen Quellen-Crawls (für die Gesamt-Auswertung)."""
    source_name: str
    scraped: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    inaktiv: int = 0
    dauer: float = 0.0
    fehler: str | None = None


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Förderdaten-Crawler — scrapt eine oder mehrere Quellen"
    )
    parser.add_argument(
        "--source",
        nargs="+",
        metavar="QUELLE",
        help=(
            f"Zu crawlende Quellen: {list(CRAWLERS)} oder 'all' für alle. "
            "Mehrere Quellen mit Leerzeichen trennen."
        ),
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Zeigt alle registrierten Crawler und beendet sich.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scrapt und loggt, schreibt aber nicht in die DB.",
    )
    parser.add_argument("--verbose", action="store_true", help="Debug-Logging aktivieren.")
    return parser.parse_args()


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


def _resolve_sources(requested: list[str]) -> list[str]:
    """Löst 'all' auf und prüft unbekannte Quellen."""
    if "all" in requested:
        return list(CRAWLERS)

    unknown = [s for s in requested if s not in CRAWLERS]
    if unknown:
        raise SystemExit(
            f"Unbekannte Quelle(n): {unknown}\n"
            f"Verfügbar: {list(CRAWLERS)}"
        )
    return requested


def filtere_regionen(records: list, zugelassen: list[str]) -> tuple[list, int]:
    """Behält Records mit leerer Region oder mindestens einer zugelassenen Region.

    Leere Region heißt „unbekannt“ (z. B. DSZ) — die bleibt, die Region liefert erst die
    KI. Ausgefilterte Records zählen für den db_writer als „nicht mehr auf der Quellseite“ und
    werden so in einem bestehenden Bestand inaktiv; auf einem neuen Server entstehen sie gar nicht.
    """
    erlaubt = {r.lower() for r in zugelassen}
    behalten = [r for r in records
                if not r.region or any(normalisiere_region([x])[0].lower() in erlaubt for x in r.region)]
    return behalten, len(records) - len(behalten)


def _crawle_eine_quelle(
        source_name: str, settings: CrawlerSettings, dry_run: bool
) -> _QuellenErgebnis:
    """Crawlt genau eine Quelle und schreibt sie in die DB.

    Läuft in einem eigenen Thread; jede Quelle bekommt ihre eigene DB-Session
    (`SessionLocal` ist pro Aufruf eine neue Verbindung — wie ein frischer
    EntityManager je Request). Fehler werden gefangen und im Ergebnis
    zurückgegeben, damit ein einzelner kaputter Crawler nicht den ganzen
    Lauf abbricht.
    """
    source_start = time.perf_counter()
    try:
        factory = CRAWLERS[source_name]
        crawler = factory(settings)

        records = crawler.crawl()
        logging.info("[%s] Gescrapte Datensätze: %s", source_name, len(records))
        records, ausgefiltert = filtere_regionen(records, settings.regionen_zugelassen)
        if ausgefiltert:
            logging.info("[%s] %s Datensätze außerhalb von %s ausgefiltert",
                         source_name, ausgefiltert, ", ".join(settings.regionen_zugelassen))

        ergebnis = _QuellenErgebnis(source_name=source_name, scraped=len(records))

        if dry_run:
            logging.info("[%s] --dry-run aktiv: keine DB-Schreibvorgänge.", source_name)
        else:
            vorfilter_skip = source_name in settings.vorfilter_skip_quellen
            if vorfilter_skip:
                logging.info("[%s] Vorfilter wird übersprungen (kuratierte Quelle)", source_name)

            with SessionLocal() as db:
                inserted, updated, skipped, inaktiv = crawler.write(
                    db, records, vorfilter_skip=vorfilter_skip
                )

            ergebnis.inserted = inserted
            ergebnis.updated = updated
            ergebnis.skipped = skipped
            ergebnis.inaktiv = inaktiv
            logging.info(
                "[%s] DB: %s neu | %s aktualisiert | %s unverändert | %s inaktiv markiert",
                source_name, inserted, updated, skipped, inaktiv,
            )

        ergebnis.dauer = time.perf_counter() - source_start
        logging.info("[%s] Laufzeit: %.1f Sekunden", source_name, ergebnis.dauer)
        return ergebnis

    except Exception as exc:
        dauer = time.perf_counter() - source_start
        logging.exception("[%s] FEHLER nach %.1f s — Quelle übersprungen", source_name, dauer)
        return _QuellenErgebnis(source_name=source_name, dauer=dauer, fehler=str(exc))


def main() -> None:
    args = _parse_args()
    _setup_logging(args.verbose)

    if args.list:
        print("Registrierte Crawler:")
        for name in CRAWLERS:
            print(f"  {name}")
        return

    if not args.source:
        raise SystemExit("Bitte --source angeben. Beispiel: --source dsee\nOder: --list")

    sources = _resolve_sources(args.source)
    settings = CrawlerSettings()
    run_start = time.perf_counter()

    # D-23: unveränderte Datensätze überspringt der db_writer — ihr Status würde nie nachgerechnet.
    if not args.dry_run:
        with SessionLocal() as db:
            schliesse_abgelaufene(db)

    # Die Quellen liegen auf verschiedenen Servern → paralleles Crawlen erhöht
    # die Last auf keinen einzelnen Server. Die Gesamtzeit fällt von der Summe
    # aller Quellen auf die langsamste Einzelquelle. Jeder Crawler nutzt intern
    # weiterhin seinen eigenen ThreadPool (verschachtelt, unkritisch bei I/O).
    # Cap (crawl_parallel_max) begrenzt gleichzeitige Quellen → Thread-Zahl und
    # parallele DB-Sessions bleiben unabhängig von der Quellenzahl beherrschbar;
    # überzählige Quellen warten automatisch in der Executor-Queue.
    max_workers = max(1, min(settings.crawl_parallel_max, len(sources)))
    logging.info(
        "Starte %s Quelle(n), max. %s gleichzeitig: %s",
        len(sources), max_workers, ", ".join(sources),
    )

    ergebnisse: list[_QuellenErgebnis] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(_crawle_eine_quelle, name, settings, args.dry_run): name
            for name in sources
        }
        for future in as_completed(future_map):
            ergebnisse.append(future.result())

    fehler = [e for e in ergebnisse if e.fehler]

    logging.info("=" * 60)
    logging.info(
        "Gesamt: %s Quellen | %s gescrapt | %s neu | %s aktualisiert | %s unverändert | %s inaktiv | %.1f s",
        len(sources),
        sum(e.scraped for e in ergebnisse),
        sum(e.inserted for e in ergebnisse),
        sum(e.updated for e in ergebnisse),
        sum(e.skipped for e in ergebnisse),
        sum(e.inaktiv for e in ergebnisse),
        time.perf_counter() - run_start,
    )
    if fehler:
        logging.warning(
            "%s Quelle(n) mit Fehler: %s",
            len(fehler),
            ", ".join(f"{e.source_name} ({e.fehler})" for e in fehler),
        )


if __name__ == "__main__":
    main()