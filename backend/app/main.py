"""Point d'entrée de l'API FastAPI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.db.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Crée les tables et met leur forme à jour au démarrage de l'API."""
    init_db()
    yield


app = FastAPI(title="Mioevents", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health():
    """Répond ok : sert à vérifier que l'API tourne."""
    return {"status": "ok"}
