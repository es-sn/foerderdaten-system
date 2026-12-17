"""KI-Pipeline-Konfiguration — Standardwerte direkt hier anpassen, nicht in .env.

.env ist ausschließlich für Secrets (API-Keys, DB-Passwort).
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class KIPipelineSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    claude_api_key: str = ""              # Secret → .env (CLAUDE_API_KEY), nur für den Claude-Fallback
    ollama_base_url: str = "http://localhost:11434"
    # Embeddings laufen NICHT mehr über Ollama, sondern über den eigenen bge-service
    # (dense + sparse). Im Docker-Netz auf http://bge:8002 überschrieben.
    bge_service_url: str = "http://localhost:8002"
    vorfilter_model: str = "llama3.2:3b"
    extraktion_model: str = "qwen2.5:7b"
    embedding_model: str = "bge-m3"       # mehrsprachig (DE), 1024-dim — löst nomic-embed-text ab
    embedding_dim: int = 1024             # Dimension MUSS zur DB-Spalte vector(N) passen
    embedding_timeout: int = 120          # Sekunden — bge-m3 Kaltstart/CPU kann dauern
    konfidenz_schwellwert: float = 0.70   # Unter diesem Wert → Claude-API-Fallback
    # D-19: Woraus Stufe 3 den Embedding-Text baut. Umschalten erfordert neue Embeddings:
    # UPDATE foerderprogramme SET beschreibung_embedding = NULL, beschreibung_sparse = NULL …
    #   "nur_beschreibung"      Stand vor D-19.
    #   "seitentext_bevorzugt"  Originalseite ersetzt den Teaser immer. Bestandsweit gemessen
    #                           2026-09-23 und verworfen (Recall@20 der d19-Fälle 17 → 14).
    #   "seitentext_bei_duennem_teaser"  nur wo der Teaser unter `seitentext_ab_teaserlaenge`
    #                           Zeichen hat — dort ist der Teaser ohnehin nichts wert.
    embedding_quelle: str = "nur_beschreibung"
    seitentext_ab_teaserlaenge: int = 300
    vorqualifizierung_model: str = "llama3.2:3b"
    vorfilter_timeout: int = 90           # Sekunden für Vorfilter (llama3.2:3b)
    # Sekunden für Extraktion (qwen2.5:7b). Gemessen 2026-10-20 auf der CPU: 224–309 s je Programm
    # mit 4.000 Zeichen, ein Lauf mit Modell-Kaltstart 414 s. Auf dem GEX45 (GPU) 2026-11-19 rund 4 s.
    # Bleibt trotzdem bei 600 s (C-31): Der Wert greift nur, wenn Ollama hängt; ein knapper Wert schickt
    # Kaltstarts oder Programme bei voller GPU unnötig an Claude, und der Laptop liest dieselbe Einstellung.
    extraktion_timeout: int = 600
    # E-14 Maßnahme 6: Wie viel Programmtext die Extraktion sieht. Voraussetzungen und Beträge stehen
    # oft hinten im Text (Review Befund 4). qwen-Grenze von 2.000 auf 4.000 angehoben; num_ctx MUSS
    # mitwachsen, sonst schneidet Ollama still bei seinem Standard-Kontext (2.048 Token) ab.
    extraktion_max_zeichen_qwen: int = 4000
    extraktion_num_ctx: int = 4096
    # Claude bekommt Beschreibung UND Seitentext (Befund 8). 12.000 Zeichen kosten rund 1 Cent mehr
    # je Fallback und decken 99 % der Texte ganz ab (Messung 2026-10-13: längste Beschreibung 8.519).
    extraktion_max_zeichen_claude: int = 12000
    vorqualifizierung_timeout: int = 120  # Sekunden — Kaltstart llama3.2:3b dauert bis zu 90 s
