"""Embeddings ohne Taxonomie-Labels für die Matching-Messung (E-14 Maßnahme 8, Variante d).

Rechnet für jedes Programm, das heute ein Embedding hat, ein zweites ohne die Labelzeile
(Förderarten, Themenfelder, Zielgruppen, Region) und legt es als Datei ab. Die Datenbank wird
NICHT verändert — `matching_eval.py --embedding-cache` liest die Datei und reicht sie an
`run_matching` durch.

Lokal über den bge-service, kostenlos. Auf der CPU rund 0,5–1 s je Programm.

    python scripts/embedding_variante.py            # alle aktiven Programme mit Embedding
    python scripts/embedding_variante.py --limit 20 # Probelauf
"""
import argparse
import logging
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.models import Foerderprogramm  # noqa: E402
from db.session import SessionLocal  # noqa: E402
from ki_pipeline.config import KIPipelineSettings  # noqa: E402
from ki_pipeline.embedding import erzeuge_embedding  # noqa: E402
from ki_pipeline.run import _build_embedding_text  # noqa: E402

CACHE_PFAD = Path(__file__).resolve().parent.parent / "output" / "eval" / "embeddings_ohne_labels.npz"

log = logging.getLogger("embedding_variante")


def _lade_programme(limit: int | None) -> list[Foerderprogramm]:
    # Dieselbe Menge wie in Stufe 3: Was dort einen Cosine bekommt, braucht einen Ersatz.
    with SessionLocal() as db:
        query = db.query(Foerderprogramm).filter(
            Foerderprogramm.beschreibung_embedding.isnot(None),
            Foerderprogramm.url_aktiv.is_(True),
            Foerderprogramm.ersetzt_durch.is_(None),
        )
        if limit:
            query = query.limit(limit)
        return query.all()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, help="nur die ersten N Programme (Probelauf)")
    args = ap.parse_args()

    settings = KIPipelineSettings()
    programme = _lade_programme(args.limit)
    log.info("%d Programme mit Embedding", len(programme))

    ids: list[str] = []
    vektoren: list[list[float]] = []
    start = time.perf_counter()
    for nr, prog in enumerate(programme, start=1):
        ergebnis = erzeuge_embedding(_build_embedding_text(prog, settings, mit_labels=False), settings)
        if ergebnis is None:
            log.warning("[%d/%d] FEHLER | %s", nr, len(programme), prog.name[:60])
            continue
        ids.append(str(prog.id))
        vektoren.append(ergebnis.dense)
        if nr % 100 == 0:
            log.info("[%d/%d] %.0f s", nr, len(programme), time.perf_counter() - start)

    fehlend = len(programme) - len(ids)
    if fehlend:
        # Eine lückenhafte Datei würde in der Messung als schlechtere Variante erscheinen
        log.error("%d Programme ohne Embedding — Datei wird trotzdem geschrieben, Messung erst nach "
                  "erneutem Lauf werten", fehlend)
    CACHE_PFAD.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(CACHE_PFAD, ids=np.array(ids), vektoren=np.array(vektoren, dtype=np.float32))
    log.info("%d Embeddings in %s (%.0f s)", len(ids), CACHE_PFAD, time.perf_counter() - start)


if __name__ == "__main__":
    main()
