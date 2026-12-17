from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from datetime import datetime, timedelta
from sqlalchemy import func
from app.models.base import Agendamento, Campanha, Cliente, LogAuditoria, Motocicleta, Oportunidade, Passagem, Unidade, Usuario
from app.schemas.crm import AgendamentoCriar, CampanhaCriar, ClienteCriar, ImportacaoLote, Login, MotocicletaCriar, PassagemCriar, UnidadeCriar, UsuarioCriar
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
    return [{'id': item.id, 'cliente_id': item.cliente_id, 'cliente_nome': nome, 'chassi': item.chassi, 'modelo': item.modelo, 'placa': item.placa, 'ano': item.ano, 'data_compra': item.data_compra, 'km': item.km, 'criado_em': item.criado_em} for item, nome in db.execute(consulta).all()]

@router.get('/passagens')
def listar_passagens(db: Session = Depends(get_db)):
    consulta = select(Passagem, Cliente.nome).join(Cliente, Cliente.id == Passagem.cliente_id).order_by(func.coalesce(Passagem.data_passagem, Passagem.criado_em).desc()).limit(200)
    return [{'id': item.id, 'cliente_id': item.cliente_id, 'cliente_nome': nome, 'motocicleta_id': item.motocicleta_id, 'origem': item.origem, 'status': item.status, 'faturamento': item.faturamento, 'data_passagem': item.data_passagem, 'km': item.km, 'tipo_servico': item.tipo_servico, 'numero_os': item.numero_os, 'observacao': item.observacao, 'criado_em': item.criado_em} for item, nome in db.execute(consulta).all()]

@router.get('/agendamentos')
def listar_agendamentos(db: Session = Depends(get_db)):
    consulta = select(Agendamento, Cliente.nome).join(Cliente, Cliente.id == Agendamento.cliente_id).order_by(Agendamento.data_hora).limit(200)
    return [{'id': item.id, 'cliente_id': item.cliente_id, 'cliente_nome': nome, 'status': item.status, 'data_hora': item.data_hora, 'tipo_servico': item.tipo_servico, 'criado_em': item.criado_em} for item, nome in db.execute(consulta).all()]

@router.get('/segmentacoes/inativos')
def clientes_inativos(dias: int = 90, unidade_id: int | None = None, db: Session = Depends(get_db)):
    if dias not in {30, 60, 90, 180, 365}: raise HTTPException(422, 'Período não permitido')
    ultima = select(Passagem.cliente_id, func.max(func.coalesce(Passagem.data_passagem, Passagem.criado_em)).label('ultima')).group_by(Passagem.cliente_id).subquery()
    consulta = select(Cliente, ultima.c.ultima).outerjoin(ultima, Cliente.id == ultima.c.cliente_id)
    if unidade_id is not None: consulta = consulta.where(Cliente.unidade_id == unidade_id)
    limite = datetime.utcnow() - timedelta(days=dias)
    return [{'cliente_id': c.id, 'nome': c.nome, 'telefone': c.telefone, 'ultima_passagem': data.isoformat() if data else None,
             'situacao': 'SEM_HISTORICO' if data is None else 'INATIVO'} for c, data in db.execute(consulta).all() if data is None or data < limite]

@router.get('/segmentacoes/resumo')
def resumo_segmentacao(unidade_id: int | None = None, db: Session = Depends(get_db)):
    base = select(Cliente.id, func.max(func.coalesce(Passagem.data_passagem, Passagem.criado_em)).label('ultima'), func.count(Passagem.id).label('passagens')).outerjoin(Passagem, Cliente.id == Passagem.cliente_id).group_by(Cliente.id)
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


def _somente_digitos(valor: str | None) -> str | None:
    digitos = ''.join(c for c in (valor or '') if c.isdigit())
    return digitos or None

@router.post('/importacao/lote')
def importar_lote(payload: ImportacaoLote, db: Session = Depends(get_db)):
    """Importação em massa idempotente da base Sances (Parauapebas).

    Dedupe: cliente por cpf_cnpj (só dígitos) ou codigo_origem; motocicleta por
    chassi; passagem por numero_os. Reimportar o mesmo lote não duplica nada:
    registros existentes têm apenas campos vazios preenchidos. Não dispara
    mensagens nem cria campanhas.
    """
    resultado = {'clientes_criados': 0, 'clientes_atualizados': 0, 'motocicletas_criadas': 0,
                 'motocicletas_atualizadas': 0, 'passagens_criadas': 0, 'passagens_ignoradas': 0,
                 'sem_cliente': 0}
    por_cpf = {}
    por_codigo = {}
    for cliente in db.scalars(select(Cliente)).all():
        if cliente.cpf_cnpj: por_cpf[_somente_digitos(cliente.cpf_cnpj)] = cliente
        if cliente.codigo_origem: por_codigo[cliente.codigo_origem] = cliente

    def localizar(cpf_cnpj, codigo_origem):
        if cpf_cnpj and _somente_digitos(cpf_cnpj) in por_cpf: return por_cpf[_somente_digitos(cpf_cnpj)]
        if codigo_origem and codigo_origem in por_codigo: return por_codigo[codigo_origem]
        return None

    for item in payload.clientes:
        dados = item.model_dump(); dados['cpf_cnpj'] = _somente_digitos(dados.get('cpf_cnpj'))
        cliente = localizar(dados.get('cpf_cnpj'), dados.get('codigo_origem'))
        if cliente is None:
            cliente = Cliente(**dados); db.add(cliente); db.flush()
            resultado['clientes_criados'] += 1
        else:
            for campo, valor in dados.items():
                if valor and not getattr(cliente, campo): setattr(cliente, campo, valor)
            resultado['clientes_atualizados'] += 1
        if cliente.cpf_cnpj: por_cpf[_somente_digitos(cliente.cpf_cnpj)] = cliente
        if cliente.codigo_origem: por_codigo[cliente.codigo_origem] = cliente

    motos_por_chassi = {m.chassi: m for m in db.scalars(select(Motocicleta)).all() if m.chassi}
    for item in payload.motocicletas:
        cliente = localizar(item.cliente_cpf_cnpj, item.cliente_codigo_origem)
        if cliente is None:
            resultado['sem_cliente'] += 1; continue
        dados = item.model_dump(exclude={'cliente_cpf_cnpj', 'cliente_codigo_origem'})
        moto = motos_por_chassi.get(dados.get('chassi')) if dados.get('chassi') else None
        if moto is None:
            moto = Motocicleta(cliente_id=cliente.id, **dados); db.add(moto); db.flush()
            resultado['motocicletas_criadas'] += 1
        else:
            for campo, valor in dados.items():
                if valor and not getattr(moto, campo): setattr(moto, campo, valor)
            resultado['motocicletas_atualizadas'] += 1
        if moto.chassi: motos_por_chassi[moto.chassi] = moto

    os_existentes = {n for n in db.scalars(select(Passagem.numero_os)).all() if n}
    for item in payload.passagens:
        if item.numero_os and item.numero_os in os_existentes:
            resultado['passagens_ignoradas'] += 1; continue
        cliente = localizar(item.cliente_cpf_cnpj, item.cliente_codigo_origem)
        if cliente is None:
            resultado['sem_cliente'] += 1; continue
        moto = motos_por_chassi.get(item.chassi) if item.chassi else None
        dados = item.model_dump(exclude={'cliente_cpf_cnpj', 'cliente_codigo_origem', 'chassi'})
        db.add(Passagem(cliente_id=cliente.id, motocicleta_id=moto.id if moto else None, **dados))
        if item.numero_os: os_existentes.add(item.numero_os)
        resultado['passagens_criadas'] += 1

    db.add(LogAuditoria(acao='IMPORTACAO_LOTE', entidade='base_sances', entidade_id='parauapebas',
                        detalhe=str(resultado)))
    db.commit()
    return resultado
