"""Stufe 3 der KI-Pipeline: Embedding via bge-service → dense + sparse.

Erzeugt zwei Repräsentationen je Text:
  - dense:  VECTOR(1024), semantische Ähnlichkeit
  - sparse: {token_id: gewicht}, gelernte Term-Gewichte für die Hybrid-Suche

⚠️ Wer die dense-Spalte vergleicht, hängt davon ab, WO gesucht wird:
  - Matching Stufe 3 (`api/matching/engine.py`) rechnet die Cosine in **Python** (`_cosine`,
    numpy) über alle Stufe-1-Kandidaten; ein Vektor-Index existiert seit E-21 nicht mehr. Bewusst so:
    exakter Recall und volle Kontrolle über die Gewichtung `0.4·tag + 0.6·vektor`; IVFFlat
    liefert bei Default `probes=1` nur ~35 % Recall@20 (Issue B-06).
  - Der einzige Nutzer des Index, die Projektideen-Strategiesuche, ist seit 2026-11-18 ausgebaut.
    Auch die Dublettenprüfung (`api/routers/foerderprogramme.py`) rechnet exakt.

Läuft NICHT mehr über Ollama, sondern über den eigenen bge-service — Ollama
liefert nur dense, sparse braucht das volle BGE-M3-Modell (FlagEmbedding).
"""
import logging
from dataclasses import dataclass

import httpx

from ki_pipeline.config import KIPipelineSettings


@dataclass
class EmbeddingResult:
    dense: list[float]
    sparse: dict[str, float]


def erzeuge_embedding(
    text: str,
    settings: KIPipelineSettings,
) -> EmbeddingResult | None:
    """Sendet Text an den bge-service und gibt dense + sparse zurück.

    Returns None bei HTTP- oder Parse-Fehler — kein Retry, nächster Programmlauf holt nach.
    """
    try:
        with httpx.Client(timeout=settings.embedding_timeout) as client:
            response = client.post(
                f"{settings.bge_service_url}/embed",
                json={"text": text},
            )
            response.raise_for_status()
        data = response.json()
        dense: list[float] = data["dense"]
        sparse: dict[str, float] = data["sparse"]
        if len(dense) != settings.embedding_dim:
            logging.warning(
                "Unerwartete Embedding-Dimension: %s (erwartet %s)",
                len(dense), settings.embedding_dim,
            )
            return None
        return EmbeddingResult(dense=dense, sparse=sparse)
    except (KeyError, TypeError) as exc:
        logging.warning("Embedding Parse-Fehler: %s", exc)
        return None
    except httpx.HTTPError as exc:
        logging.warning("Embedding HTTP-Fehler: %s", exc)
        return None