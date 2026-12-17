"""Stufe 2c der KI-Pipeline: Originalseite des Fördergebers holen (D-19).

624 im Matching sichtbare Programme tragen unter 800 Zeichen Beschreibung — meist einen
Aggregator-Teaser. Die Messung D-19 (11 Messpaare) zeigt: Wird der
Teaser im Embedding durch den Text der Originalseite **ersetzt**, steigen Recall@5 und MRR,
Recall@20 bleibt gleich. Anhängen ist die schlechteste Variante.

Bewusste Festlegungen:
- **Kein Sprachmodell.** Der Gewinn liegt im Embedding-Text, nicht in einer Extraktion. Damit
  kostet die Stufe nichts und läuft in Minuten statt Stunden über den ganzen Bestand.
- **`beschreibung` bleibt unverändert**, der Seitentext steht in einer eigenen Spalte. Der Schalter
  `embedding_quelle` in `ki_pipeline/config.py` entscheidet, ob Stufe 3 ihn benutzt.
- **Formvorfilter statt Modellurteil** (Stichprobe 2026-09-12: 11 von 12 Ausschussseiten sind
  vorab an der Linkform erkennbar): keine PDFs, keine Videoplattformen, keine bloßen
  Domainwurzeln. Bloße Startseiten können ausnahmsweise brauchbar sein (Bildungsstiftung
  Rhenania) — sie laufen darum nicht als Fehler, sondern gar nicht erst mit.
- **robots.txt wird respektiert**, je Domain einmal geholt und im Lauf zwischengespeichert.
- **Fehlschläge werden vermerkt**, nicht wiederholt: `seitentext_status` plus Datum, neuer Versuch
  erst nach `_WIEDERHOLUNG_TAGE`.
"""
import argparse
import logging
import re
import time
from datetime import date, timedelta
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import and_, func, or_

from db.models import Foerderprogramm
from db.session import SessionLocal
from ki_pipeline.config import KIPipelineSettings
from utils.prompt_schutz import injection_verdacht
from utils.seitentext import sichtbarer_text

logger = logging.getLogger(__name__)

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FoerderBot/1.0; +https://github.com/es-sn/foerderdaten-system)"}
_TIMEOUT = 20.0
_PAUSE_SEKUNDEN = 1.0
# 12.000 statt 4.000 (2026-10-20): Der Claude-Fallback der Extraktion liest bis zu 12.000 Zeichen
# (`extraktion_max_zeichen_claude`); Fristen und Beträge stehen oft hinten auf der Seite. Alle
# anderen Leser kürzen selbst (Eignungsprüfung 5.000, qwen-Skripte 2.500), das Embedding nutzt den
# Seitentext nicht (`embedding_quelle`).
_TEXT_MAX_ZEICHEN = 12000
_MIN_SEITENTEXT = 300           # darunter ist es Navigation, kein Inhalt
_DUENNER_TEXT_AB = 800          # Schwelle aus D-19
_AUFFRISCHUNG_TAGE = 180        # erfolgreich geholte Seiten erneut ansehen
_WIEDERHOLUNG_TAGE = 90         # nach einem Fehlschlag erneut versuchen
_PDF_ODER_VIDEO = re.compile(r"\.pdf($|\?)|youtube\.com|youtu\.be|vimeo\.com", re.IGNORECASE)


def _ist_tiefer_link(url: str) -> bool:
    """Zeigt der Link auf eine Unterseite? Domainwurzeln liefern selten Förderinhalt."""
    pfad = urlparse(url).path.strip("/")
    return bool(pfad)


def _robots_erlaubt(url: str, cache: dict[str, RobotFileParser | None]) -> bool:
    teile = urlparse(url)
    basis = f"{teile.scheme}://{teile.netloc}"
    if basis not in cache:
        parser = RobotFileParser()
        parser.set_url(f"{basis}/robots.txt")
        try:
            antwort = httpx.get(f"{basis}/robots.txt", timeout=10.0, headers=_HEADERS,
                                follow_redirects=True)
            parser.parse(antwort.text.splitlines() if antwort.status_code == 200 else [])
        except httpx.HTTPError:
            parser = None  # keine robots.txt erreichbar → wie „keine Einschränkung"
        cache[basis] = parser
    parser = cache[basis]
    return parser.can_fetch(_HEADERS["User-Agent"], url) if parser else True


def hole_seitentext(url: str) -> tuple[str | None, str]:
    """Holt die Seite und gibt (text, status) zurück. text ist None, wenn nichts Brauchbares kam."""
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=True, headers=_HEADERS) as client:
            antwort = client.get(url)
            antwort.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return None, f"http_{exc.response.status_code}"
    except httpx.HTTPError as exc:
        logger.debug("Stufe 2c: %s nicht erreichbar: %s", url, exc)
        return None, "nicht_erreichbar"

    if "html" not in antwort.headers.get("content-type", "").lower():
        return None, "kein_html"

    text = sichtbarer_text(antwort.text)

    if len(text) < _MIN_SEITENTEXT:
        return None, "zu_kurz"

    fund = injection_verdacht(text)
    if fund:
        logger.warning("Verdacht auf Prompt Injection auf %s: „%s\"", url, fund)
    return text[:_TEXT_MAX_ZEICHEN], "ok"


def _lade_kandidaten(limit: int | None, alle: bool) -> list[Foerderprogramm]:
    """Sichtbare Programme mit dünnem Text, tiefem Link und fälligem Abruf."""
    heute = date.today()
    faellig = or_(
        Foerderprogramm.seitentext_geholt_am.is_(None),
        and_(
            Foerderprogramm.seitentext_status == "ok",
            Foerderprogramm.seitentext_geholt_am < heute - timedelta(days=_AUFFRISCHUNG_TAGE),
        ),
        and_(
            Foerderprogramm.seitentext_status != "ok",
            Foerderprogramm.seitentext_geholt_am < heute - timedelta(days=_WIEDERHOLUNG_TAGE),
        ),
    )
    bedingungen = [
        Foerderprogramm.url_aktiv.is_(True),
        Foerderprogramm.ersetzt_durch.is_(None),
        Foerderprogramm.manuell_gepflegt.is_(False),
        Foerderprogramm.quellen_url.isnot(None),
        faellig,
    ]
    if not alle:
        bedingungen.append(or_(
            Foerderprogramm.beschreibung.is_(None),
            func.length(Foerderprogramm.beschreibung) < _DUENNER_TEXT_AB,
        ))

    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(and_(*bedingungen)).order_by(Foerderprogramm.name)
        if limit:
            query = query.limit(limit)
        records = query.all()
        db.expunge_all()
        return records


def run(limit: int | None = None, dry_run: bool = False, alle: bool = False) -> None:
    settings = KIPipelineSettings()
    kandidaten = _lade_kandidaten(limit, alle)
    logger.info("Stufe 2c: %s Programme mit dünnem Text und fälligem Abruf", len(kandidaten))

    robots_cache: dict[str, RobotFileParser | None] = {}
    zaehler: dict[str, int] = {}
    heute = date.today()

    for i, kandidat in enumerate(kandidaten, 1):
        url = kandidat.quellen_url or ""
        if _PDF_ODER_VIDEO.search(url):
            status, text = "pdf_oder_video", None
        elif not _ist_tiefer_link(url):
            status, text = "nur_startseite", None
        elif not _robots_erlaubt(url, robots_cache):
            status, text = "robots", None
        else:
            text, status = hole_seitentext(url)
            time.sleep(_PAUSE_SEKUNDEN)

        zaehler[status] = zaehler.get(status, 0) + 1
        logger.info("[%s/%s] %-16s %s Zeichen | %s", i, len(kandidaten), status,
                    len(text) if text else 0, kandidat.name[:50])

        if dry_run:
            continue
        with SessionLocal() as db:
            prog = db.get(Foerderprogramm, kandidat.id)
            if text and prog.seitentext != text:
                prog.seitentext = text
                # Embedding nur neu rechnen, wenn Stufe 3 den Seitentext auch benutzt.
                if settings.embedding_quelle == "seitentext_bevorzugt":
                    prog.beschreibung_embedding = None
                    prog.beschreibung_sparse = None
            prog.seitentext_status = status
            prog.seitentext_geholt_am = heute
            db.commit()

    logger.info("Stufe 2c fertig: %s", ", ".join(f"{k}={v}" for k, v in sorted(zaehler.items())))


def main() -> None:
    parser = argparse.ArgumentParser(description="KI-Pipeline Stufe 2c: Originalseiten holen (D-19)")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true", help="nichts schreiben, nur berichten")
    parser.add_argument("--alle", action="store_true",
                        help="nicht auf dünne Beschreibungen beschränken")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s")
    run(limit=args.limit, dry_run=args.dry_run, alle=args.alle)


if __name__ == "__main__":
    main()
