from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from datetime import datetime, timedelta
from sqlalchemy import func
from app.models.base import Agendamento, Campanha, Cliente, LogAuditoria, Motocicleta, Oportunidade, Passagem, Unidade, Usuario
from app.schemas.crm import AgendamentoCriar, CampanhaCriar, ClienteCriar, Login, MotocicletaCriar, PassagemCriar, UnidadeCriar, UsuarioCriar
from app.core.security import hash_password, verify_password

router = APIRouter(prefix="/api/v1")

@router.post('/usuarios', status_code=201)
def criar_usuario(payload: UsuarioCriar, db: Session = Depends(get_db)):
    if payload.perfil not in {'ADMIN', 'GESTOR', 'OPERADOR', 'CONSULTOR', 'LEITURA'}: raise HTTPException(422, 'Perfil inválido')
    if db.scalar(select(Usuario).where(Usuario.email == payload.email.lower())): raise HTTPException(409, 'E-mail já cadastrado')
    usuario = Usuario(email=payload.email.lower(), senha_hash=hash_password(payload.senha), perfil=payload.perfil, unidade_id=payload.unidade_id)
    db.add(usuario); db.commit(); db.refresh(usuario)
    return {'id': usuario.id, 'email': usuario.email, 'perfil': usuario.perfil}

@router.post('/auth/login')
def login(payload: Login, db: Session = Depends(get_db)):
    usuario = db.scalar(select(Usuario).where(Usuario.email == payload.email.lower()))
    if not usuario or not usuario.ativo or not verify_password(payload.senha, usuario.senha_hash): raise HTTPException(401, 'Credenciais inválidas')
    return {'usuario_id': usuario.id, 'perfil': usuario.perfil, 'unidade_id': usuario.unidade_id}


@router.get("/status")
def status():
    cfg = settings()
    return {"ambiente": cfg.app_env, "disparos_ativos": cfg.crm_disparos_ativos,
            "whatsapp_modo_simulacao": cfg.whatsapp_modo_simulacao,
            "ia_respostas_automaticas": cfg.ia_respostas_automaticas}


@router.get("/unidades")
def listar_unidades(db: Session = Depends(get_db)):
    return db.scalars(select(Unidade).order_by(Unidade.nome)).all()


@router.post("/unidades", status_code=201)
def criar_unidade(payload: UnidadeCriar, db: Session = Depends(get_db)):
    if db.scalar(select(Unidade).where(Unidade.nome == payload.nome)):
        raise HTTPException(409, "Unidade já cadastrada")
    unidade = Unidade(nome=payload.nome)
    db.add(unidade); db.commit(); db.refresh(unidade)
    return unidade


@router.get("/clientes")
def listar_clientes(q: str | None = None, db: Session = Depends(get_db)):
    consulta = select(Cliente).order_by(Cliente.nome).limit(100)
    if q:
        consulta = consulta.where(Cliente.nome.ilike(f"%{q.strip()}%"))
    return db.scalars(consulta).all()


@router.post("/clientes", status_code=201)
def criar_cliente(payload: ClienteCriar, db: Session = Depends(get_db)):
    cliente = Cliente(**payload.model_dump())
    db.add(cliente); db.flush()
    db.add(LogAuditoria(acao="CRIAR", entidade="cliente", entidade_id=str(cliente.id)))
    db.commit(); db.refresh(cliente)
    return cliente

@router.post('/motocicletas', status_code=201)
def criar_motocicleta(payload: MotocicletaCriar, db: Session = Depends(get_db)):
    if not db.get(Cliente, payload.cliente_id): raise HTTPException(404, 'Cliente não encontrado')
    if payload.chassi and db.scalar(select(Motocicleta).where(Motocicleta.chassi == payload.chassi)):
        raise HTTPException(409, 'Chassi já cadastrado')
    item = Motocicleta(**payload.model_dump()); db.add(item); db.commit(); db.refresh(item); return item

@router.post('/passagens', status_code=201)
def criar_passagem(payload: PassagemCriar, db: Session = Depends(get_db)):
    if not db.get(Cliente, payload.cliente_id): raise HTTPException(404, 'Cliente não encontrado')
    item = Passagem(**payload.model_dump()); db.add(item); db.commit(); db.refresh(item); return item

@router.get('/clientes/{cliente_id}/historico')
def historico(cliente_id: int, db: Session = Depends(get_db)):
    if not db.get(Cliente, cliente_id): raise HTTPException(404, 'Cliente não encontrado')
    return {'passagens': db.scalars(select(Passagem).where(Passagem.cliente_id == cliente_id)).all(),
            'motocicletas': db.scalars(select(Motocicleta).where(Motocicleta.cliente_id == cliente_id)).all()}

@router.post('/agendamentos', status_code=201)
def criar_agendamento(payload: AgendamentoCriar, db: Session = Depends(get_db)):
    if not db.get(Cliente, payload.cliente_id): raise HTTPException(404, 'Cliente não encontrado')
    try: data = datetime.fromisoformat(payload.data_hora)
    except ValueError: raise HTTPException(422, 'Data/hora inválida')
    item = Agendamento(cliente_id=payload.cliente_id, data_hora=data, tipo_servico=payload.tipo_servico)
    db.add(item); db.commit(); db.refresh(item); return item

@router.get('/motocicletas')
def listar_motocicletas(db: Session = Depends(get_db)):
    consulta = select(Motocicleta, Cliente.nome).join(Cliente, Cliente.id == Motocicleta.cliente_id).order_by(Cliente.nome, Motocicleta.modelo).limit(200)
    return [{'id': item.id, 'cliente_id': item.cliente_id, 'cliente_nome': nome, 'chassi': item.chassi, 'modelo': item.modelo, 'placa': item.placa, 'criado_em': item.criado_em} for item, nome in db.execute(consulta).all()]

@router.get('/passagens')
def listar_passagens(db: Session = Depends(get_db)):
    consulta = select(Passagem, Cliente.nome).join(Cliente, Cliente.id == Passagem.cliente_id).order_by(Passagem.criado_em.desc()).limit(200)
    return [{'id': item.id, 'cliente_id': item.cliente_id, 'cliente_nome': nome, 'motocicleta_id': item.motocicleta_id, 'origem': item.origem, 'status': item.status, 'faturamento': item.faturamento, 'criado_em': item.criado_em} for item, nome in db.execute(consulta).all()]

@router.get('/agendamentos')
def listar_agendamentos(db: Session = Depends(get_db)):
    consulta = select(Agendamento, Cliente.nome).join(Cliente, Cliente.id == Agendamento.cliente_id).order_by(Agendamento.data_hora).limit(200)
    return [{'id': item.id, 'cliente_id': item.cliente_id, 'cliente_nome': nome, 'status': item.status, 'data_hora': item.data_hora, 'tipo_servico': item.tipo_servico, 'criado_em': item.criado_em} for item, nome in db.execute(consulta).all()]

@router.get('/segmentacoes/inativos')
def clientes_inativos(dias: int = 90, unidade_id: int | None = None, db: Session = Depends(get_db)):
    if dias not in {30, 60, 90, 180, 365}: raise HTTPException(422, 'Período não permitido')
    ultima = select(Passagem.cliente_id, func.max(Passagem.criado_em).label('ultima')).group_by(Passagem.cliente_id).subquery()
    consulta = select(Cliente, ultima.c.ultima).outerjoin(ultima, Cliente.id == ultima.c.cliente_id)
    if unidade_id is not None: consulta = consulta.where(Cliente.unidade_id == unidade_id)
    limite = datetime.utcnow() - timedelta(days=dias)
    return [{'cliente_id': c.id, 'nome': c.nome, 'telefone': c.telefone, 'ultima_passagem': data.isoformat() if data else None,
             'situacao': 'SEM_HISTORICO' if data is None else 'INATIVO'} for c, data in db.execute(consulta).all() if data is None or data < limite]

@router.get('/segmentacoes/resumo')
def resumo_segmentacao(unidade_id: int | None = None, db: Session = Depends(get_db)):
    base = select(Cliente.id, func.max(Passagem.criado_em).label('ultima'), func.count(Passagem.id).label('passagens')).outerjoin(Passagem, Cliente.id == Passagem.cliente_id).group_by(Cliente.id)
    if unidade_id is not None: base = base.where(Cliente.unidade_id == unidade_id)
    hoje = datetime.utcnow()
    dados = db.execute(base).all()
    resultado = {'sem_historico': 0, '30': 0, '60': 0, '90': 0, '180': 0, '365': 0, 'total': len(dados)}
    for _, ultima, _ in dados:
        if not ultima: resultado['sem_historico'] += 1; continue
        dias = (hoje - ultima).days
        for faixa in (30, 60, 90, 180, 365):
            if dias >= faixa: resultado[str(faixa)] += 1
    return resultado


@router.get("/campanhas")
def listar_campanhas(db: Session = Depends(get_db)):
    return db.scalars(select(Campanha).order_by(Campanha.criado_em.desc())).all()


@router.post("/campanhas", status_code=201)
def criar_campanha(payload: CampanhaCriar, db: Session = Depends(get_db)):
    campanha = Campanha(**payload.model_dump(), status="RASCUNHO")
    db.add(campanha); db.flush()
    db.add(LogAuditoria(acao="CRIAR_RASCUNHO", entidade="campanha", entidade_id=str(campanha.id)))
    db.commit(); db.refresh(campanha)
    return campanha


@router.post("/campanhas/{campanha_id}/iniciar")
def iniciar_campanha(campanha_id: int, db: Session = Depends(get_db)):
    campanha = db.get(Campanha, campanha_id)
    if not campanha:
        raise HTTPException(404, "Campanha não encontrada")
    if not settings().crm_disparos_ativos:
        raise HTTPException(409, "Disparos bloqueados pela configuração do servidor")
    raise HTTPException(409, "Provedor WhatsApp ainda não homologado")
