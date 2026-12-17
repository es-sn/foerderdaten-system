from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_JWT_DEFAULTS = {"changeme-set-JWT_SECRET-in-env", "", "secret"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_url: str = "postgresql://foerder:@localhost:5432/foerderdb"
    jwt_secret: str = "changeme-set-JWT_SECRET-in-env"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480  # 8 Stunden
    python_env: str = "development"
    # Erlaubte CORS-Origins für Production; in .env als JSON-Array setzen:
    # CORS_ORIGINS=["https://foerder.deine-stiftung.de"]
    cors_origins: list[str] = ["http://localhost:5173"]
    claude_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    # Suchprofil-Ableitung (AP-14). Gehört hierher und nicht in ki_pipeline/config.py, weil der
    # Aufruf synchron aus der API kommt, nicht aus der Pipeline. Beim Modellwechsel (A-06,
    # betriebshandbuch.md Abschnitt 5) mit `extraktion_model` zusammen umstellen — sonst laufen
    # zwei KI-Stufen auf verschiedenen Modellen (B-27).
    suchprofil_model: str = "qwen2.5:7b"
    # 300 s statt 180 (B-28): Gemessen am 2026-09-20 dauert der Aufruf mit WARMEM Modell 187 s —
    # der alte Wert schnitt ihn um sieben Sekunden ab, und jede Anfrage fiel auf Claude zurück.
    # Engpass ist die Ausgabe (190 Token bei 1,3 Token/s auf der CPU), nicht der Kaltstart.
    # Auf dem GEX45 (GPU) gemessen 2026-11-20: kalt 7,4 s, warm 4,0 s. Der Server setzt darum
    # SUCHPROFIL_TIMEOUT=60 in .env; 300 s bleiben hier für den Laptop.
    suchprofil_timeout: int = 300
    # Embeddings laufen über den eigenen bge-service (dense + sparse), nicht Ollama.
    # Im Docker-Netz auf http://bge:8002 überschrieben.
    bge_service_url: str = "http://localhost:8002"
    # Embedding-Modell für Matching und Dublettenprüfung.
    # MUSS mit ki_pipeline/config.py und der DB-Spalte vector(N) übereinstimmen.
    embedding_model: str = "bge-m3"
    embedding_dim: int = 1024
    # Hybrid-Suche (dense + sparse) in Matching-Stufe 3. Default aus: der aktuelle
    # Korpus (Sachsen/Zivilgesellschaft) profitiert kaum von sparse — erst aktivieren,
    # wenn EU-Strukturfonds-Daten mit echten Fachbegriffen geladen sind (Memory
    # project_hybrid_search). rrf_k klein, weil der Korpus klein ist.
    hybrid_aktiv: bool = False
    # RRF = Reciprocal Rank Fusion: verschmilzt dense- und sparse-Rangliste über den
    # RANG (1/(rrf_k+rang)), nicht über die unvergleichbaren Score-Werte. Kleines k
    # gewichtet die Spitzenplätze stärker — passend für unseren kleinen Korpus.
    rrf_k: int = 15
    # E-14 Maßnahme 8: Sortierung der Kandidaten in Matching-Stufe 3 (Auswahl des Claude-Fensters)
    # und Endsortierung ohne Claude. „gewichtet" ist der Stand vor dem Review und bleibt Standard,
    # bis das neue Gold-Set entschieden hat. Die übrigen Werte existieren für die Messung
    # (`matching_eval.py --variante`): vektor = nur Cosine, rrf = Rangfusion aus Tag- und
    # Cosine-Rang, normiert = Cosine im Kandidatenfeld auf 0–1 gestreckt, dann gewichtet.
    matching_stufe3_modus: Literal["gewichtet", "vektor", "rrf", "normiert"] = "gewichtet"
    # E-14 Maßnahme 9: Claude-Fenster auf so viele gleichzeitige Reranking-Aufrufe verteilen.
    # Messung 2026-10-20 (Gold-Set v3, je 3 Läufe): 5 Pakete 15 s statt 57 s je Matching, Recall@20
    # gleich, MRR 0,692 statt 0,674, Kosten rund 25 % höher (der gemeinsame Kopf geht fünfmal mit).
    # 1 = ein Aufruf wie vor der Maßnahme.
    matching_rerank_pakete: int = 5
    # AP-08 Alert-Engine
    resend_api_key: str = ""
    resend_from_email: str = "alerts@foerderdaten.de"

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_must_be_secure(cls, v: str) -> str:
        if v in _INSECURE_JWT_DEFAULTS:
            raise ValueError(
                "JWT_SECRET ist nicht gesetzt oder enthält einen unsicheren Platzhalter. "
                "Bitte JWT_SECRET in .env auf einen zufälligen 64-Zeichen-Hex-String setzen: "
                "python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return v


settings = Settings()