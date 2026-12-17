"""Misst die Per-Programm-Laufzeit der KI-Pipeline (Stufe 1-3) an echten Programmen.

Liest ein Sample aus der DB und ruft Vorfilter, Extraktion und Embedding direkt auf.
SCHREIBT NICHTS in die DB — dient nur der Laufzeit-Hochrechnung für einen Tageslauf.

Erster Aufruf je Modell = Kaltstart (Modell wird in den RAM geladen); Folgeaufrufe = warm.
Beide werden getrennt ausgewiesen, weil ein echter Lauf nur EINEN Kaltstart je Modell hat.

Verwendung:
  python -m scripts.benchmark_pipeline --n 8
"""
import argparse
import time

from sqlalchemy import func

from ki_pipeline.config import KIPipelineSettings
from ki_pipeline.embedding import erzeuge_embedding
from ki_pipeline.extraktion import extrahiere_programm
from ki_pipeline.vorfilter import check_relevance
from db.models import Foerderprogramm
from db.session import SessionLocal


def _lade_sample(n: int) -> list[Foerderprogramm]:
    with SessionLocal() as db:
        records = (
            db.query(Foerderprogramm)
            .filter(Foerderprogramm.beschreibung.isnot(None))
            .order_by(func.random())
            .limit(n)
            .all()
        )
        db.expunge_all()
        return records


def _build_embedding_text(prog: Foerderprogramm) -> str:
    parts = [prog.name]
    if prog.beschreibung:
        parts.append(prog.beschreibung)
    return "\n".join(parts)


def _zusammenfassung(name: str, zeiten: list[float]) -> None:
    if not zeiten:
        print(f"{name}: keine Messungen")
        return
    kaltstart = zeiten[0]
    warm = zeiten[1:] if len(zeiten) > 1 else []
    warm_avg = sum(warm) / len(warm) if warm else float("nan")
    print(f"\n{name}")
    print(f"  Kaltstart (1. Aufruf): {kaltstart:6.2f} s")
    if warm:
        print(f"  Warm  (Ø {len(warm):2d} Aufrufe): {warm_avg:6.2f} s  "
              f"(min {min(warm):.2f} / max {max(warm):.2f})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=8, help="Stichprobengröße je Stufe")
    args = parser.parse_args()

    settings = KIPipelineSettings()
    sample = _lade_sample(args.n)
    print(f"Sample: {len(sample)} Programme | Ollama: {settings.ollama_base_url}")

    # --- Stufe 1: Vorfilter (llama3.2:3b) ---
    s1: list[float] = []
    for prog in sample:
        t0 = time.perf_counter()
        check_relevance(
            titel=prog.name,
            beschreibung=prog.beschreibung,
            settings=settings,
            themenfelder=prog.themenfelder or [],
            zielgruppen=prog.zielgruppen or [],
            betrag_max=float(prog.betrag_max) if prog.betrag_max else None,
            frist=prog.frist,
        )
        s1.append(time.perf_counter() - t0)
    _zusammenfassung("Stufe 1 — Vorfilter (llama3.2:3b)", s1)

    # --- Stufe 2: Extraktion (qwen2.5:7b, evtl. Claude-Fallback) ---
    s2: list[float] = []
    fallbacks = 0
    for prog in sample:
        t0 = time.perf_counter()
        erg = extrahiere_programm(
            titel=prog.name,
            foerdergeber=prog.foerdergeber,
            beschreibung=prog.beschreibung,
            settings=settings,
        )
        s2.append(time.perf_counter() - t0)
        if erg is not None and erg.via_fallback:
            fallbacks += 1
    _zusammenfassung("Stufe 2 — Extraktion (qwen2.5:7b)", s2)
    print(f"  davon Claude-Fallback: {fallbacks}/{len(s2)}")

    # --- Stufe 3: Embedding (bge-m3) ---
    s3: list[float] = []
    for prog in sample:
        t0 = time.perf_counter()
        erzeuge_embedding(_build_embedding_text(prog), settings)
        s3.append(time.perf_counter() - t0)
    _zusammenfassung("Stufe 3 — Embedding (bge-m3)", s3)


if __name__ == "__main__":
    main()