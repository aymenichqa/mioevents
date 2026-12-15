"""Point d'entrée de l'API FastAPI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.db.database import Base, engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Crée les tables au démarrage de l'API."""
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Mioevents", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health():
    """Répond ok : sert à vérifier que l'API tourne."""
    return {"status": "ok"}
