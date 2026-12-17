"""Embedding-Microservice für BGE-M3 — liefert dense UND sparse.

Warum ein eigener Service statt Ollama?
  Ollama liefert über /api/embeddings nur den 1024-dim dense-Vektor. Die
  sparse-Repräsentation (gelernte Term-Gewichte, vergleichbar mit einem
  IDF-gewichteten Stichwort-Index) ist über Ollama nicht erreichbar. Für
  exakte Fachbegriffe (z.B. EU-Strukturfonds: "De-minimis", "EFRE", "§ 53
  AGVO") braucht das Matching aber genau dieses lexikalische Signal.

Wie ein eigenständiger Spring-Boot-Microservice: kapselt das Modell, spricht
nur HTTP/JSON, kennt die übrige Anwendung nicht.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bge-service")

# Wird beim Start einmalig geladen (Modul-global, wie eine @Bean-Singleton-Instanz).
_model = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _model
    from FlagEmbedding import BGEM3FlagModel

    log.info("Lade BGE-M3 … (erster Start lädt ~2 GB herunter, bitte warten)")
    # use_fp16=True halbiert den RAM-Bedarf bei minimalem Genauigkeitsverlust.
    _model = BGEM3FlagModel("BAAI/bge-m3", use_fp16=True)
    log.info("Service ist bereit")
    yield
    _model = None


app = FastAPI(title="BGE-M3 Embedding-Service", lifespan=lifespan)


class EmbedRequest(BaseModel):
    text: str


class EmbedResponse(BaseModel):
    dense: list[float]            # 1024-dim, cosine-fertig normiert
    sparse: dict[str, float]      # {token_id: gewicht} — gelernte Term-Gewichte


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "ready": _model is not None}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest) -> EmbedResponse:
    # ⚠️ KEIN "query:"/"passage:"-Präfix — das gilt nur für E5-Modelle und
    # würde BGE-M3 schaden. Roher Text rein.
    out = _model.encode(
        [req.text],
        # max_length explizit auf BGE-M3-Maximum: FlagEmbedding-Default ist 512 →
        # längere Förderprogramm-Texte würden sonst hinten abgeschnitten und
        # verlören die Voraussetzungs-Details (auch im sparse-Vektor). Nur Obergrenze,
        # kein Padding — kurze Texte bleiben gleich schnell.
        max_length=8192,
        return_dense=True,
        return_sparse=True,
        return_colbert_vecs=False,
    )
    dense = out["dense_vecs"][0].tolist()
    # lexical_weights: defaultdict mit numpy-float32-Werten → in pures JSON wandeln
    sparse = {str(token): float(gewicht) for token, gewicht in out["lexical_weights"][0].items()}
    return EmbedResponse(dense=dense, sparse=sparse)
