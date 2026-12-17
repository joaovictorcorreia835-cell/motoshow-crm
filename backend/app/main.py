from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path
from app.api.routes import router
from sqlalchemy import text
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


COLUNAS_NOVAS = {
    "clientes": {"telefone2": "VARCHAR(20)", "email": "VARCHAR(180)", "cpf_cnpj": "VARCHAR(20)", "cidade": "VARCHAR(120)",
                 "whatsapp_opt_in": "BOOLEAN DEFAULT FALSE", "whatsapp_opt_out_em": "TIMESTAMP"},
    "motocicletas": {"ano": "VARCHAR(10)", "data_compra": "DATE", "km": "INTEGER"},
    "passagens": {"data_passagem": "TIMESTAMP", "km": "INTEGER", "tipo_servico": "VARCHAR(80)",
                  "numero_os": "VARCHAR(30)", "observacao": "TEXT"},
}

def _migracao_leve() -> None:
    """Adiciona colunas novas em bancos existentes (PostgreSQL/SQLite), sem apagar dados."""
    with engine.begin() as conexao:
        for tabela, colunas in COLUNAS_NOVAS.items():
            for coluna, tipo in colunas.items():
                if engine.dialect.name == "postgresql":
                    conexao.execute(text(f'ALTER TABLE {tabela} ADD COLUMN IF NOT EXISTS {coluna} {tipo}'))
                else:
                    existentes = {linha[1] for linha in conexao.execute(text(f"PRAGMA table_info({tabela})"))}
                    if coluna not in existentes:
                        conexao.execute(text(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}"))
        # Índices do WhatsApp (sintaxe válida em PostgreSQL e SQLite).
        # A tabela mensagens_whatsapp é criada pelo create_all no startup.
        conexao.execute(text("CREATE INDEX IF NOT EXISTS ix_clientes_whatsapp_opt_in ON clientes (whatsapp_opt_in)"))
        if engine.dialect.name == "postgresql":
            conexao.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_passagens_numero_os ON passagens (numero_os) WHERE numero_os IS NOT NULL"))
            conexao.execute(text("CREATE INDEX IF NOT EXISTS ix_clientes_cpf_cnpj ON clientes (cpf_cnpj)"))
            conexao.execute(text("CREATE INDEX IF NOT EXISTS ix_passagens_data_passagem ON passagens (data_passagem)"))

@app.on_event("startup")
def iniciar_banco() -> None:
    Base.metadata.create_all(bind=engine)
    _migracao_leve()


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    return {"status": "ready"}
