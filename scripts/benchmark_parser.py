# -*- coding: utf-8 -*-
"""Misst GET-Dauer vs. Parse-Dauer und vergleicht html.parser gegen lxml.

Hintergrund: Im Dry-Run lag die Crawl-Zeit bei ~1 s je Record. Diese Zeit ist
GET-Antwort + lokales BeautifulSoup-Parsing. Dieses Skript trennt beide Anteile
und vergleicht den Parser `html.parser` (reines Python, langsam) mit `lxml`
(C-Bibliothek, schnell) auf DEMSELBEN HTML.

Anders als die Crawl-Zeit ist die Parse-Dauer reine lokale CPU-Arbeit —
unabhängig von Serverlast/Drosselung. Eine kleine Stichprobe genügt also für
eine belastbare Aussage, ob ein Parserwechsel echten Gewinn brächte (server- und
risikoneutral, anders als mehr Worker).

Nur Quellen, deren `quellen_url` die tatsächlich abgerufene Seite ist.

Ausführen (Venv aktiviert, foerder_postgres up):
    python scripts/benchmark_parser.py
    python scripts/benchmark_parser.py --sources dsee --sample 8
"""
import argparse
import io
import statistics
import sys
import time

import requests
from bs4 import BeautifulSoup
from sqlalchemy import text

from db.session import SessionLocal

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# ─── Konfiguration ────────────────────────────────────────────────────────────
SOURCES: dict[str, str] = {
    "dsee": "DSEE Förderdatenbank",
    "dsz": "Deutsches Stiftungszentrum",
    "engagementpreis": "Deutscher Engagementpreis%",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
}

DEFAULT_SAMPLE = 6
DEFAULT_GAP = 1.0
TIMEOUT = 20
PARSE_WIEDERHOLUNGEN = 3   # je HTML mehrfach parsen, Minimum nehmen (entrauscht die CPU-Messung)
# ─── Ende Konfiguration ─────────────────────────────────────────────────────────


def hole_urls(name_like: str, n: int) -> list[str]:
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT f.quellen_url FROM foerderprogramme f "
                "JOIN quellen q ON q.id = f.quellen_id "
                "WHERE q.name LIKE :name AND f.quellen_url IS NOT NULL "
                "ORDER BY random() LIMIT :n"
            ),
            {"name": name_like, "n": n},
        ).all()
    return [r[0] for r in rows]


def _parse_min(html: str, parser: str) -> float:
    """Minimale Parse-Dauer über mehrere Wiederholungen (reine CPU-Zeit)."""
    bester = float("inf")
    for _ in range(PARSE_WIEDERHOLUNGEN):
        t0 = time.perf_counter()
        BeautifulSoup(html, parser)
        bester = min(bester, time.perf_counter() - t0)
    return bester


def miss_quelle(key: str, name_like: str, sample: int, gap: float) -> dict[str, list[float]]:
    urls = hole_urls(name_like, sample)
    werte: dict[str, list[float]] = {"get": [], "html": [], "lxml": [], "kb": []}
    if not urls:
        print(f"  [{key}] keine URLs in der DB (Muster: {name_like}) — übersprungen")
        return werte

    with requests.Session() as session:
        session.headers.update(HEADERS)
        for i, url in enumerate(urls, start=1):
            try:
                t0 = time.perf_counter()
                resp = session.get(url, timeout=TIMEOUT)
                t_get = time.perf_counter() - t0
                resp.raise_for_status()
                html = resp.text

                t_html = _parse_min(html, "html.parser")
                t_lxml = _parse_min(html, "lxml")

                werte["get"].append(t_get)
                werte["html"].append(t_html)
                werte["lxml"].append(t_lxml)
                werte["kb"].append(len(html) / 1024)
                print(
                    f"  [{key}] {i}/{len(urls)}  GET {t_get:6.3f}s | "
                    f"html.parser {t_html:6.3f}s | lxml {t_lxml:6.3f}s | {len(html) / 1024:5.0f} KB"
                )
            except Exception as exc:
                print(f"  [{key}] {i}/{len(urls)}  FEHLER: {exc}")
            if i < len(urls):
                time.sleep(gap)
    return werte


def _med(xs: list[float]) -> float:
    return statistics.median(xs) if xs else 0.0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sources", nargs="+", choices=list(SOURCES), default=list(SOURCES))
    parser.add_argument("--sample", type=int, default=DEFAULT_SAMPLE)
    parser.add_argument("--gap", type=float, default=DEFAULT_GAP)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    print(f"Parser-Test — {args.sample} Seiten je Quelle, {PARSE_WIEDERHOLUNGEN}× parsen (Minimum)\n")

    zusammenfassung: list[tuple[str, float, float, float]] = []
    for key in args.sources:
        print(f"Quelle: {key}")
        w = miss_quelle(key, SOURCES[key], args.sample, args.gap)
        if w["html"]:
            zusammenfassung.append((key, _med(w["get"]), _med(w["html"]), _med(w["lxml"])))
        print()

    print("=" * 78)
    print("Zusammenfassung (Mediane):")
    print(f"  {'Quelle':16s} {'GET':>8s} {'html.parser':>13s} {'lxml':>9s} {'Speedup':>9s} {'Parse-Anteil':>13s}")
    for key, get, html, lxml in zusammenfassung:
        speedup = html / lxml if lxml > 0 else 0.0
        # grober Parse-Anteil an einem ~1 s Record (GET-Idle + html-Parse als Näherung)
        anteil = html / (get + html) * 100 if (get + html) > 0 else 0.0
        print(
            f"  {key:16s} {get:7.3f}s {html:12.3f}s {lxml:8.3f}s "
            f"{speedup:7.1f}× {anteil:11.0f}%"
        )
    print()
    print("Lesart: 'Speedup' = wie viel schneller lxml parst. 'Parse-Anteil' = html-Parse")
    print("relativ zu (GET-idle + html-Parse). Hoher Anteil + hoher Speedup → lxml lohnt sich.")


if __name__ == "__main__":
    main()