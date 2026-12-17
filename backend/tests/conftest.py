import os
import tempfile
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.database import Base, get_db
from app.main import app
from app.models import base  # noqa: F401

@pytest.fixture(autouse=True)
def banco_exclusivo():
    fd, caminho = tempfile.mkstemp(prefix='motoshow_crm_test_', suffix='.db')
    os.close(fd)
    engine_teste = create_engine(f'sqlite:///{caminho}', connect_args={'check_same_thread': False})
    sessao_teste = sessionmaker(bind=engine_teste, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=engine_teste)
    def db_teste():
        db = sessao_teste()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db] = db_teste
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine_teste)
    engine_teste.dispose()
    os.unlink(caminho)
