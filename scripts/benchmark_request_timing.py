# -*- coding: utf-8 -*-
"""Misst die echte HTTP-Antwortzeit pro Quelle.

Zweck: herausfinden, wie tief `*_rate_limit_sec` (crawler/config.py) gesetzt
werden kann, bevor ein einzelner Worker latenzgebunden wird. Gemessen wird die
reine GET-Dauer (Netzwerk + Server-Rendering) — OHNE Rate-Limit-Pause und OHNE
Parsing. Genau dieser Wert ist die Untergrenze, die 1 Worker nicht unterbieten
kann: ist `min_interval_sec` kleiner als die Antwortzeit, bringt es nichts mehr,
weil die Requests seriell auf die Antwort warten.

Nur Quellen, deren `quellen_url` auch die tatsächlich abgerufene Seite ist
(dsee, dsz, engagementpreis). Aggregatoren wie foerderalternativen/dias
speichern externe Förderer-Links → die würden den falschen Server messen.

Höflichkeit: kleine Stichprobe je Quelle (Default 6) mit Pause dazwischen. Die
Pause zählt NICHT zur Messung (gestoppt wird nur der GET selbst).

Ausführen (Venv aktiviert, foerder_postgres up):
    python scripts/benchmark_request_timing.py
    python scripts/benchmark_request_timing.py --sources dsee dsz --sample 8 --gap 1.5
"""
import argparse
import io
import statistics
import sys
import time

import requests
from sqlalchemy import text

from db.session import SessionLocal

# Windows-Terminal: UTF-8 erzwingen, damit Umlaute/Sonderzeichen korrekt ausgegeben werden
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# ─── Konfiguration ────────────────────────────────────────────────────────────
# Kurzschlüssel → LIKE-Muster auf quellen.name. Bewusst nur Quellen, bei denen
# quellen_url == die tatsächlich gecrawlte Seite ist (siehe Modul-Docstring).
SOURCES: dict[str, str] = {
    "dsee": "DSEE Förderdatenbank",
    "dsz": "Deutsches Stiftungszentrum",
    "engagementpreis": "Deutscher Engagementpreis%",
}

# Browser-UA — die Crawler treten ebenfalls als Browser auf (robots sperrt KI-Bots).
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
}

DEFAULT_SAMPLE = 6   # Requests je Quelle — klein halten (höflich)
DEFAULT_GAP = 1.0    # Sekunden Pause zwischen Messungen (zählt NICHT zur Messung)
TIMEOUT = 20
# ─── Ende Konfiguration ─────────────────────────────────────────────────────────


def hole_urls(name_like: str, n: int) -> list[str]:
    """Zieht n zufällige quellen_url aus der DB für die gegebene Quelle."""
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT f.quellen_url "
                "FROM foerderprogramme f "
                "JOIN quellen q ON q.id = f.quellen_id "
                "WHERE q.name LIKE :name AND f.quellen_url IS NOT NULL "
                "ORDER BY random() "
                "LIMIT :n"
            ),
            {"name": name_like, "n": n},
        ).all()
    return [r[0] for r in rows]


def miss_quelle(key: str, name_like: str, sample: int, gap: float) -> list[float]:
    """Misst die GET-Dauer für eine Stichprobe von URLs der Quelle."""
    urls = hole_urls(name_like, sample)
    if not urls:
        print(f"  [{key}] keine URLs in der DB (Muster: {name_like}) — übersprungen")
        return []

    zeiten: list[float] = []
    with requests.Session() as session:
        session.headers.update(HEADERS)
        for i, url in enumerate(urls, start=1):
            try:
                t0 = time.perf_counter()
                resp = session.get(url, timeout=TIMEOUT)
                dauer = time.perf_counter() - t0
                resp.raise_for_status()
                zeiten.append(dauer)
                print(f"  [{key}] {i}/{len(urls)}  {dauer:6.3f}s  {url}")
            except Exception as exc:
                print(f"  [{key}] {i}/{len(urls)}  FEHLER: {exc}")
            if i < len(urls):
                time.sleep(gap)   # Höflichkeitspause — außerhalb der Messung
    return zeiten


def drucke_zeile(key: str, zeiten: list[float]) -> tuple[str, float] | None:
    """Druckt die Statistik einer Quelle und gibt (key, median) zurück."""
    if not zeiten:
        return None
    median = statistics.median(zeiten)
    print(
        f"  {key:16s} n={len(zeiten):2d}  "
        f"min={min(zeiten):6.3f}  median={median:6.3f}  "
        f"mittel={statistics.fmean(zeiten):6.3f}  max={max(zeiten):6.3f}  (s)"
    )
    return key, median


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--sources", nargs="+", choices=list(SOURCES), default=list(SOURCES),
        help="Zu messende Quellen (Default: alle brauchbaren).",
    )
    parser.add_argument("--sample", type=int, default=DEFAULT_SAMPLE, help="Requests je Quelle.")
    parser.add_argument("--gap", type=float, default=DEFAULT_GAP, help="Pause zwischen Messungen (s).")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    print(f"Timing-Test — {args.sample} Requests je Quelle, {args.gap}s Pause dazwischen\n")

    mediane: list[tuple[str, float]] = []
    for key in args.sources:
        print(f"Quelle: {key}")
        zeiten = miss_quelle(key, SOURCES[key], args.sample, args.gap)
        zeile = drucke_zeile(key, zeiten)
        if zeile:
            mediane.append(zeile)
        print()

    print("=" * 70)
    print("Zusammenfassung — Median = Antwortzeit-Boden für 1 Worker:")
    for key, median in sorted(mediane, key=lambda x: x[1], reverse=True):
        # min_interval unter den Median zu setzen bringt mit 1 Worker nichts mehr
        empfehlung = round(median + 0.1, 1)   # etwas Luft über dem Median
        print(
            f"  {key:16s} Antwortzeit-Median {median:5.3f}s  →  "
            f"sinnvolles min_interval ≈ {empfehlung}s (tiefer nur mit mehreren Workern / Skizze A)"
        )


if __name__ == "__main__":
    main()