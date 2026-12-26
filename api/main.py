
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config import settings
from api.routes.health import router as health_router
from api.routes import ingestion
from api.routes import cleaning
from api.routes.storage import router as storage_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Remove expired or incomplete dataset sessions at startup.
    removed_sessions = ingestion.session_manager.cleanup_expired_sessions()
    print(
        f"Session cleanup complete. Removed {removed_sessions} expired session(s)."
    )

    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Local-first conversational data analytics platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(ingestion.router)
app.include_router(cleaning.router)
app.include_router(storage_router)

@app.get("/")
def root():
    return {
        "application": settings.APP_NAME,
        "status": "running",
    }
