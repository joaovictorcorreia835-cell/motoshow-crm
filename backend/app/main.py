from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path
from app.api.routes import router
from app.core.database import Base, engine
from app.models import base  # noqa: F401

app = FastAPI(title="MOTOSHOW CRM", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
static_dir = Path(__file__).resolve().parent.parent / "static"
if static_dir.exists():
    app.mount('/assets', StaticFiles(directory=static_dir / 'assets'), name='assets')

@app.get('/')
def frontend():
    return FileResponse(static_dir / 'index.html')


@app.on_event("startup")
def iniciar_banco() -> None:
    Base.metadata.create_all(bind=engine)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    return {"status": "ready"}
