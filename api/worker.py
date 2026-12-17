"""Trigger-Service für n8n-Integration (Vorstufe zu AP-05).

n8n ruft diese Endpunkte per HTTP-Request auf einem Cron-Schedule auf.
Alle Pipeline-Tasks laufen im Hintergrund — n8n bekommt sofort 202 zurück
und wartet nicht auf den Abschluss.

Endpunkte:
  GET  /health              → Liveness-Check
  POST /pipeline/crawler    → Crawler starten (?source=all)
  POST /pipeline/ki         → KI-Pipeline Stufe 1+2+3 starten
  POST /pipeline/ki/1       → Nur Stufe 1 (Vorfilter)
  POST /pipeline/ki/2       → Nur Stufe 2 (Extraktion)
  POST /pipeline/ki/3       → Nur Stufe 3 (Embedding)
  POST /pipeline/full       → Crawler + KI Stufe 1+2+3 in einem Lauf
  POST /pipeline/status     → Antragsstatus aus Frist nachrechnen (täglich, D-23)
"""
import logging
import subprocess
import sys

from fastapi import BackgroundTasks, FastAPI

from crawler.db_writer import schliesse_abgelaufene
from db.session import SessionLocal

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

app = FastAPI(title="Förderdaten Worker", version="0.1.0")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/pipeline/crawler", status_code=202)
def run_crawler(background_tasks: BackgroundTasks, source: str = "all"):
    """Startet den Crawler im Hintergrund."""
    background_tasks.add_task(_task_crawler, source)
    return {"status": "gestartet", "source": source}


@app.post("/pipeline/ki", status_code=202)
def run_ki(background_tasks: BackgroundTasks):
    """Startet KI-Pipeline Stufe 1+2+3 im Hintergrund."""
    background_tasks.add_task(_task_ki)
    return {"status": "gestartet", "stufen": [1, 2, 3]}


@app.post("/pipeline/ki/1", status_code=202)
def run_ki_stufe1(background_tasks: BackgroundTasks):
    """Startet nur KI-Pipeline Stufe 1 (Vorfilter) im Hintergrund."""
    background_tasks.add_task(_task_ki_stufe, 1)
    return {"status": "gestartet", "stufe": 1}


@app.post("/pipeline/ki/2", status_code=202)
def run_ki_stufe2(background_tasks: BackgroundTasks):
    """Startet nur KI-Pipeline Stufe 2 (Extraktion) im Hintergrund."""
    background_tasks.add_task(_task_ki_stufe, 2)
    return {"status": "gestartet", "stufe": 2}


@app.post("/pipeline/ki/3", status_code=202)
def run_ki_stufe3(background_tasks: BackgroundTasks):
    """Startet nur KI-Pipeline Stufe 3 (Embedding) im Hintergrund."""
    background_tasks.add_task(_task_ki_stufe, 3)
    return {"status": "gestartet", "stufe": 3}


@app.post("/pipeline/full", status_code=202)
def run_full(background_tasks: BackgroundTasks, source: str = "all"):
    """Crawler + KI-Pipeline Stufe 1+2+3 sequenziell in einem Lauf."""
    background_tasks.add_task(_task_full, source)
    return {"status": "gestartet", "source": source, "stufen": [1, 2, 3]}


@app.post("/pipeline/status")
def run_status() -> dict:
    """Schließt Programme mit abgelaufener Frist (D-23).

    Synchron und ohne Subprozess, anders als die übrigen Endpunkte: ein einzelnes UPDATE,
    Millisekunden — n8n bekommt die Anzahl direkt zurück.
    """
    with SessionLocal() as db:
        return {"status": "erledigt", "geschlossen": schliesse_abgelaufene(db)}


def _task_crawler(source: str) -> None:
    logging.info("Worker: Crawler gestartet (source=%s)", source)
    result = subprocess.run(
        [sys.executable, "-m", "crawler.run", "--source", source],
        cwd="/app",
    )
    if result.returncode != 0:
        logging.error("Worker: Crawler mit Fehler beendet (returncode=%s)", result.returncode)
    else:
        logging.info("Worker: Crawler abgeschlossen")


def _task_full(source: str) -> None:
    _task_crawler(source)
    for stufe in [1, 2, 3]:
        _task_ki_stufe(stufe)
    _task_konfidenz_nachrechnen()


def _task_ki() -> None:
    for stufe in [1, 2, 3]:
        _task_ki_stufe(stufe)
    _task_konfidenz_nachrechnen()


def _task_konfidenz_nachrechnen() -> None:
    """C-18: Der Score entsteht in der Extraktion und veraltet, sobald Crawler, Regeln oder
    Korrekturen Felder ändern. Am Ende jedes Laufs einmal aus dem Datensatz nachrechnen."""
    logging.info("Worker: konfidenz_score nachrechnen gestartet")
    result = subprocess.run(
        [sys.executable, "-m", "scripts.konfidenz_nachrechnen", "--apply", "--zeige", "0"],
        cwd="/app",
    )
    if result.returncode != 0:
        logging.error("Worker: konfidenz_score nachrechnen mit Fehler beendet")
    else:
        logging.info("Worker: konfidenz_score nachrechnen abgeschlossen")


def _task_ki_stufe(stufe: int) -> None:
    logging.info("Worker: KI-Pipeline Stufe %s gestartet", stufe)
    result = subprocess.run(
        [sys.executable, "-m", "ki_pipeline.run", "--stufe", str(stufe)],
        cwd="/app",
    )
    if result.returncode != 0:
        logging.error("Worker: KI Stufe %s mit Fehler beendet", stufe)
    else:
        logging.info("Worker: KI Stufe %s abgeschlossen", stufe)