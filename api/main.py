import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import settings
from api.deps import get_db
from api.routers import alerts, anfragen, auth, eignungspruefung, foerderprogramme, matching, merkliste, organisationen, projektideen, quellen, suchprofile

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)

_log = logging.getLogger(__name__)

# In Production: Swagger deaktivieren (kein Auth-Schutz auf /docs).
_docs_url = "/docs" if settings.python_env == "development" else None

app = FastAPI(
    title="Förderdaten-System API",
    version="0.1.0",
    docs_url=_docs_url,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.python_env == "development" else settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    logging.error("Unhandled exception: %s %s — %r", request.method, request.url, exc)
    return JSONResponse(status_code=500, content={"detail": "Interner Serverfehler"})


app.include_router(auth.router)
app.include_router(anfragen.router)
app.include_router(organisationen.router)
app.include_router(suchprofile.router)
app.include_router(foerderprogramme.router)
app.include_router(quellen.router)
app.include_router(merkliste.router)
app.include_router(matching.router)
app.include_router(alerts.router)
app.include_router(eignungspruefung.router)
app.include_router(projektideen.router)


@app.get("/health", tags=["System"])
async def health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok", "db": db_status, "version": app.version}
