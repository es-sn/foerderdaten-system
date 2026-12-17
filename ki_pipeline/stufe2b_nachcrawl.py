"""Stufe 2b der KI-Pipeline: Trägerseiten nachcrawlen (C-06).

Programme mit `konfidenz_score < konfidenz_schwellwert` haben eine zu dünne Quellbeschreibung —
der Aggregator-Teaser trägt die Felder nicht. Bei DSEE liegt die Originalseite des Fördergebers in
`begleitdokumente["traeger_webseite"]`. Diese Stufe holt sie, hängt den Text an die vorhandene
Beschreibung und lässt qwen noch einmal extrahieren.

Bewusste Festlegungen:
- **Nur qwen, kein Claude-Fallback.** Die Stufe läuft über den ganzen Bestand und soll nichts
  kosten; was danach unter der Schwelle bleibt, holt die reguläre Stufe 2 ohnehin nie wieder ab.
- **Übernommen wird nur ein besseres Ergebnis** (höherer konfidenz_score). Sonst würde ein
  schlechterer Lauf eine gute Extraktion überschreiben.
- **Gefüllt werden nur Lücken** — dieselbe Regel wie in `run.py`: was Crawler oder Kuratierung
  geliefert haben, bleibt stehen.
- **`beschreibung` bleibt unverändert.** Der Seitentext geht in den Prompt, nicht in die Datenbank:
  er ist ungeprüfter Fremdtext, und das Embedding soll weiter auf dem Quelltext beruhen (D-19
  behandelt die Frage, ob Originalseiten in die Beschreibung gehören).
- `manuell_gepflegt` und ersetzte Datensätze werden nie angefasst.
"""
import argparse
import logging
import time
from datetime import date

import httpx
from sqlalchemy import and_, or_

from db.models import Foerderprogramm
from db.session import SessionLocal
from ki_pipeline.config import KIPipelineSettings
from ki_pipeline.extraktion import _extrahiere_via_ollama, konfidenz_aus_datensatz
from utils.prompt_schutz import injection_verdacht
from utils.seitentext import sichtbarer_text

logger = logging.getLogger(__name__)

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FoerderBot/1.0; +https://github.com/es-sn/foerderdaten-system)"}
_TIMEOUT = 20.0
_PAUSE_SEKUNDEN = 1.0          # Höflichkeitspause zwischen zwei Trägerseiten
# Gemessen 2026-09-22 auf dem Laptop (CPU): qwen verarbeitet den Prompt mit rund 11 Token/s, ein
# Prompt aus Beschreibung + 4.000 Zeichen Seitentext lief in den 360-s-Timeout der Stufe 2.
# Darum kürzerer Seitentext UND ein eigenes, großzügigeres Zeitlimit für diese Stufe.
_SEITENTEXT_MAX_ZEICHEN = 2500
_EXTRAKTION_TIMEOUT = 900
_MIN_SEITENTEXT = 200           # darunter lohnt der zweite Extraktionslauf nicht


def _normalisiere_url(url: str) -> str:
    url = url.strip()
    return url if url.startswith(("http://", "https://")) else f"https://{url}"


def _get(url: str) -> httpx.Response:
    with httpx.Client(timeout=_TIMEOUT, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(url)
        response.raise_for_status()
        return response


def hole_seitentext(url: str) -> str | None:
    """Holt die Trägerseite und gibt sichtbaren Text zurück (wie in api.ki_autofill).

    Bei kaputtem Zertifikat (mehrere kleine Stiftungsseiten haben einen Hostname-Mismatch) wird
    einmal über http nachgefasst: Wir lesen eine öffentliche Seite, schicken nichts hin, und ohne
    diesen Versuch fiele die Seite ganz aus. Die Ausweichung wird protokolliert.
    """
    ziel = _normalisiere_url(url)
    try:
        response = _get(ziel)
    except httpx.ConnectError as exc:
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc) or not ziel.startswith("https://"):
            logger.warning("Stufe 2b: Trägerseite nicht erreichbar [%s]: %s", url, exc)
            return None
        logger.warning("Stufe 2b: Zertifikat ungültig, Versuch über http [%s]", url)
        try:
            response = _get("http://" + ziel.removeprefix("https://"))
        except httpx.HTTPError as exc2:
            logger.warning("Stufe 2b: Trägerseite nicht erreichbar [%s]: %s", url, exc2)
            return None
    except httpx.HTTPError as exc:
        logger.warning("Stufe 2b: Trägerseite nicht erreichbar [%s]: %s", url, exc)
        return None

    text = sichtbarer_text(response.text)

    fund = injection_verdacht(text)
    if fund:
        logger.warning("Verdacht auf Prompt Injection auf %s: „%s\"", url, fund)
    return text[:_SEITENTEXT_MAX_ZEICHEN] or None


def _lade_kandidaten(settings: KIPipelineSettings, limit: int | None) -> list[Foerderprogramm]:
    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(
            and_(
                Foerderprogramm.url_aktiv.is_(True),
                Foerderprogramm.ersetzt_durch.is_(None),
                Foerderprogramm.manuell_gepflegt.is_(False),
                Foerderprogramm.konfidenz_score.isnot(None),
                Foerderprogramm.konfidenz_score < settings.konfidenz_schwellwert,
                Foerderprogramm.begleitdokumente["traeger_webseite"].astext.isnot(None),
                or_(
                    Foerderprogramm.begleitdokumente["stufe2b"].astext.is_(None),
                    # erneut versuchen, falls der letzte Versuch die Seite nicht erreichte
                    Foerderprogramm.begleitdokumente["stufe2b"]["seitentext_zeichen"].astext == "0",
                ),
            )
        ).order_by(Foerderprogramm.konfidenz_score)
        if limit:
            query = query.limit(limit)
        records = query.all()
        db.expunge_all()
        return records


def _uebernehme(prog: Foerderprogramm, ergebnis, seitentext_zeichen: int, alt: float) -> list[str]:
    """Füllt Lücken aus dem neuen Ergebnis. Gibt die geänderten Feldnamen zurück."""
    geaendert: list[str] = []
    if not prog.foerderarten and ergebnis.foerderarten:
        prog.foerderarten = ergebnis.foerderarten
        geaendert.append("foerderarten")
    if not prog.zielgruppen and ergebnis.zielgruppen:
        prog.zielgruppen = ergebnis.zielgruppen
        geaendert.append("zielgruppen")
    if not prog.themenfelder and ergebnis.themenfelder:
        prog.themenfelder = ergebnis.themenfelder
        geaendert.append("themenfelder")
    if not prog.region and ergebnis.region:
        prog.region = ergebnis.region
        geaendert.append("region")
    if prog.betrag_min is None and ergebnis.betrag_min is not None:
        prog.betrag_min = ergebnis.betrag_min
        geaendert.append("betrag_min")
    if prog.betrag_max is None and ergebnis.betrag_max is not None:
        prog.betrag_max = ergebnis.betrag_max
        geaendert.append("betrag_max")
    if prog.frist is None and ergebnis.frist is not None:
        prog.frist = ergebnis.frist
        geaendert.append("frist")
    if ergebnis.eigenanteil_erforderlich is not None and prog.eigenanteil_erforderlich is None:
        prog.eigenanteil_erforderlich = ergebnis.eigenanteil_erforderlich
        prog.eigenanteil_text = ergebnis.eigenanteil_text
        prog.eigenanteil_quote_prozent = ergebnis.eigenanteil_quote_prozent
        geaendert.append("eigenanteil")
    # antragsstatus bleibt regelbasiert (db_writer), themenfelder-Vorrang wie in run.py.
    if geaendert:
        # NICHT den Score des Extraktionsergebnisses übernehmen: Übernommen wird nur ein Teil der
        # Felder (antragsstatus etwa bleibt regelbasiert), sonst beschriebe der Score einen
        # Datensatz, den es so nicht gibt. Der Score ist regelbasiert — also aus dem Datensatz
        # selbst nachrechnen.
        prog.konfidenz_score = konfidenz_aus_datensatz(prog)
        # KI-Felder geändert → Embeddings neu rechnen (Stufe 3)
        prog.beschreibung_embedding = None
        prog.beschreibung_sparse = None
    prog.begleitdokumente = {
        **(prog.begleitdokumente or {}),
        "stufe2b": {
            "datum": date.today().isoformat(),
            "seitentext_zeichen": seitentext_zeichen,
            "konfidenz_vorher": alt,
            "felder": geaendert,
        },
    }
    return geaendert


def run(limit: int | None = None, dry_run: bool = False) -> None:
    settings = KIPipelineSettings(extraktion_timeout=_EXTRAKTION_TIMEOUT)
    kandidaten = _lade_kandidaten(settings, limit)
    logger.info("Stufe 2b: %s Programme mit Trägerseite und Konfidenz < %s",
                len(kandidaten), settings.konfidenz_schwellwert)

    ohne_seite = unveraendert = verbessert = 0
    for i, kandidat in enumerate(kandidaten, 1):
        url = (kandidat.begleitdokumente or {}).get("traeger_webseite")
        seitentext = hole_seitentext(url) if url else None
        if not seitentext or len(seitentext) < _MIN_SEITENTEXT:
            logger.info("[%s/%s] KEIN TEXT | %s", i, len(kandidaten), kandidat.name[:55])
            ohne_seite += 1
            if not dry_run:
                with SessionLocal() as db:
                    prog = db.get(Foerderprogramm, kandidat.id)
                    prog.begleitdokumente = {
                        **(prog.begleitdokumente or {}),
                        "stufe2b": {"datum": date.today().isoformat(), "seitentext_zeichen": 0},
                    }
                    db.commit()
            time.sleep(_PAUSE_SEKUNDEN)
            continue

        # Seite vorn (Review Befund 12): qwen sieht nur extraktion_max_zeichen_qwen Zeichen. Stand die
        # Beschreibung vorn, fiel ausgerechnet der nachgeholte Seitentext dem Schnitt zum Opfer.
        volltext = f"{seitentext}\n\n{kandidat.beschreibung or ''}"
        ergebnis = _extrahiere_via_ollama(kandidat.name, kandidat.foerdergeber or "", volltext, settings)
        if ergebnis is None:
            logger.warning("[%s/%s] EXTRAKTION FEHLGESCHLAGEN | %s", i, len(kandidaten), kandidat.name[:55])
            continue

        alt = float(kandidat.konfidenz_score)
        if ergebnis.konfidenz_score <= alt:
            logger.info("[%s/%s] nicht besser (%.2f ≤ %.2f) | %s",
                        i, len(kandidaten), ergebnis.konfidenz_score, alt, kandidat.name[:55])
            unveraendert += 1
        if dry_run:
            logger.info("[%s/%s] PROBELAUF | %.2f → %.2f | %s Zeichen Seitentext | %s",
                        i, len(kandidaten), alt, ergebnis.konfidenz_score, len(seitentext),
                        kandidat.name[:55])
            time.sleep(_PAUSE_SEKUNDEN)
            continue

        with SessionLocal() as db:
            prog = db.get(Foerderprogramm, kandidat.id)
            geaendert = (
                _uebernehme(prog, ergebnis, len(seitentext), alt)
                if ergebnis.konfidenz_score > alt
                else _uebernehme_nur_protokoll(prog, len(seitentext))
            )
            neuer_score = float(prog.konfidenz_score)
            db.commit()
        if geaendert:
            verbessert += 1
            logger.info("[%s/%s] ERGÄNZT %.2f → %.2f | %s | %s",
                        i, len(kandidaten), alt, neuer_score,
                        ", ".join(geaendert), kandidat.name[:55])
        time.sleep(_PAUSE_SEKUNDEN)

    logger.info("Stufe 2b fertig: %s verbessert | %s ohne Gewinn | %s ohne Trägerseitentext",
                verbessert, unveraendert, ohne_seite)


def _uebernehme_nur_protokoll(prog: Foerderprogramm, seitentext_zeichen: int) -> list[str]:
    """Kein besseres Ergebnis — nur festhalten, dass die Seite geprüft wurde."""
    prog.begleitdokumente = {
        **(prog.begleitdokumente or {}),
        "stufe2b": {
            "datum": date.today().isoformat(),
            "seitentext_zeichen": seitentext_zeichen,
            "felder": [],
        },
    }
    return []


def main() -> None:
    parser = argparse.ArgumentParser(description="KI-Pipeline Stufe 2b: Trägerseiten nachcrawlen (C-06)")
    parser.add_argument("--limit", type=int, default=None, help="nur die N schwächsten Programme")
    parser.add_argument("--dry-run", action="store_true", help="nichts schreiben, nur berichten")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s")
    run(limit=args.limit, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
