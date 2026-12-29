from sqlalchemy.exc import IntegrityError
from app.models.base import LoteDisparoWhatsApp
from app.schemas.crm import WhatsAppDisparoSelecionados
import hashlib
import hmac
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from datetime import datetime, timedelta
from sqlalchemy import func
from app.models.base import Agendamento, Campanha, Cliente, LogAuditoria, MensagemWhatsApp, Motocicleta, Oportunidade, Passagem, Unidade, Usuario
from app.schemas.crm import AgendamentoCriar, CampanhaCriar, ClienteCriar, ImportacaoLote, Login, MotocicletaCriar, PassagemCriar, UnidadeCriar, UsuarioCriar, WhatsAppLembretesCriar, WhatsAppOptInRequest, WhatsAppOptOutRequest, WhatsAppPreviewRequest, WhatsAppProcessarRequest
from app.core.security import hash_password, verify_password
from app.services import whatsapp as whatsapp_service
from app.services import metricas_retorno as metricas_service
from app.services import respostas_whatsapp as respostas_service

logger = logging.getLogger(__name__)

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
    return [{'cliente_id': c.id, 'nome': c.nome, 'telefone': c.telefone, 'telefone2': c.telefone2, 'ultima_passagem': data.isoformat() if data else None,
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


# ------------------------------------------------------------------ WhatsApp
# Padrão: desligado/simulado. O envio real é governado pelas flags:
# WHATSAPP_ENABLED=true + WHATSAPP_MODO_SIMULACAO=false +
# WHATSAPP_ACCESS_TOKEN + WHATSAPP_PHONE_NUMBER_ID + CRM_DISPAROS_ATIVOS=true.
# Sem todas elas, o serviço marca a mensagem SIMULADA e nada sai.
# Nenhum endpoint abaixo expõe token/segredo (só booleanos de presença).

def _mensagem_whatsapp_dict(m: MensagemWhatsApp) -> dict:
    try:
        variaveis = json.loads(m.variaveis or "{}")
    except (ValueError, TypeError):
        variaveis = {}
    return {
        "id": m.id, "cliente_id": m.cliente_id, "campanha_id": m.campanha_id,
        "motocicleta_id": m.motocicleta_id, "template": m.template,
        "telefone_destino": m.telefone_destino, "variaveis": variaveis,
        "mensagem_preview": m.mensagem_preview, "status": m.status,
        "agendada_para": m.agendada_para.isoformat() if m.agendada_para else None,
        "enviada_em": m.enviada_em.isoformat() if m.enviada_em else None,
        "provider_message_id": m.provider_message_id, "erro": m.erro,
        "criado_em": m.criado_em.isoformat() if m.criado_em else None,
        "atualizado_em": m.atualizado_em.isoformat() if m.atualizado_em else None,
    }


def _validar_janela(dias_min: int, dias_max: int) -> None:
    if dias_max <= dias_min:
        raise HTTPException(422, "dias_max deve ser maior que dias_min")


@router.get("/whatsapp/status")
def whatsapp_status():
    cfg = settings()
    motivos = whatsapp_service.motivos_bloqueio(cfg)
    return {
        "enabled": cfg.whatsapp_enabled,
        "configurado": bool(cfg.whatsapp_access_token and cfg.whatsapp_phone_number_id),
        "tem_access_token": bool(cfg.whatsapp_access_token),
        "tem_phone_number_id": bool(cfg.whatsapp_phone_number_id),
        "tem_business_account_id": bool(cfg.whatsapp_business_account_id),
        "tem_verify_token": bool(cfg.whatsapp_verify_token),
        "disparos_ativos": cfg.crm_disparos_ativos,
        "pode_enviar_real": whatsapp_service.pode_enviar_real(cfg),
        "modo_simulacao": cfg.whatsapp_modo_simulacao,
        "motivos_bloqueio": motivos,
        "template_lembrete": cfg.whatsapp_template_lembrete,
        "template_language": cfg.whatsapp_template_language,
        "api_version": cfg.whatsapp_api_version,
        "lembrete_dias_min": cfg.whatsapp_lembrete_dias_min,
        "lembrete_dias_max": cfg.whatsapp_lembrete_dias_max,
    }


@router.get("/whatsapp/elegiveis")
def whatsapp_elegiveis(dias_min: int | None = None, dias_max: int | None = None,
                       limite: int = 100, db: Session = Depends(get_db)):
    cfg = settings()
    dias_min = cfg.whatsapp_lembrete_dias_min if dias_min is None else dias_min
    dias_max = cfg.whatsapp_lembrete_dias_max if dias_max is None else dias_max
    if dias_min < 0 or dias_max < 1:
        raise HTTPException(422, "dias_min/dias_max inválidos")
    _validar_janela(dias_min, dias_max)
    itens = whatsapp_service.listar_elegiveis(db, dias_min=dias_min, dias_max=dias_max, limite=limite)
    return {"total": len(itens), "dias_min": dias_min, "dias_max": dias_max, "itens": itens}


@router.get("/whatsapp/metricas")
def whatsapp_metricas(janela_dias: int = 60, meses: int = 12,
                      db: Session = Depends(get_db)):
    """Métricas de retorno do chamamento: funil dos disparos, série
    mensal histórica de retorno (linha de base, independente de disparo)
    e comparativo com lembrete vs. sem lembrete. Somente leitura —
    definições exatas em app/services/metricas_retorno.py."""
    if not (1 <= janela_dias <= 365):
        raise HTTPException(422, "janela_dias deve estar entre 1 e 365")
    if not (1 <= meses <= 24):
        raise HTTPException(422, "meses deve estar entre 1 e 24")
    cfg = settings()
    return metricas_service.resumo_metricas(
        db, janela_dias=janela_dias, meses=meses,
        dias_min=cfg.whatsapp_lembrete_dias_min,
        dias_max=cfg.whatsapp_lembrete_dias_max)


@router.post("/whatsapp/lembretes/preview")
def whatsapp_lembretes_preview(payload: WhatsAppPreviewRequest, db: Session = Depends(get_db)):
    """Gera previews sem gravar (padrão) ou grava como RASCUNHO se pedido."""
    _validar_janela(payload.dias_min, payload.dias_max)
    itens = whatsapp_service.listar_elegiveis(
        db, dias_min=payload.dias_min, dias_max=payload.dias_max,
        limite=payload.limite, cliente_ids=payload.cliente_ids,
        apenas_preview=True)
    gravados = ignorados = 0
    if payload.gravar_rascunho and itens:
        criadas, ignorados = whatsapp_service.criar_fila(
            db, itens, status="RASCUNHO", campanha_id=payload.campanha_id)
        db.add(LogAuditoria(acao="WHATSAPP_PREVIEW_RASCUNHO", entidade="mensagens_whatsapp",
                            entidade_id="lote", detalhe=f"criadas={len(criadas)} ignoradas={ignorados}"))
        db.commit()
        gravados = len(criadas)
    return {"total": len(itens), "gravados_rascunho": gravados,
            "ignorados_duplicados": ignorados, "itens": itens}


@router.post("/whatsapp/lembretes", status_code=201)
def whatsapp_lembretes_criar(payload: WhatsAppLembretesCriar, db: Session = Depends(get_db)):
    """Cria a fila (AGENDADA ou RASCUNHO) a partir dos elegíveis/cliente_ids.

    Opt-in é sempre exigido; quem já tem pendente do mesmo template é pulado.
    Criar a fila NÃO envia nada — o envio (ou simulação) é em /fila/processar.
    """
    _validar_janela(payload.dias_min, payload.dias_max)
    itens = whatsapp_service.listar_elegiveis(
        db, dias_min=payload.dias_min, dias_max=payload.dias_max,
        limite=payload.limite, cliente_ids=payload.cliente_ids)
    criadas, ignorados = whatsapp_service.criar_fila(
        db, itens, status=payload.status, agendada_para=payload.agendada_para,
        campanha_id=payload.campanha_id)
    db.add(LogAuditoria(acao="WHATSAPP_FILA_CRIAR", entidade="mensagens_whatsapp",
                        entidade_id="lote",
                        detalhe=f"status={payload.status} criadas={len(criadas)} ignoradas={ignorados}"))
    db.commit()
    for m in criadas:
        db.refresh(m)
    return {"criadas": len(criadas), "ignoradas_duplicados": ignorados,
            "elegiveis": len(itens),
            "modo_simulacao": not whatsapp_service.pode_enviar_real(settings()),
            "itens": [_mensagem_whatsapp_dict(m) for m in criadas]}


def _moto_da_passagem_mais_recente(db: Session, cliente_id: int) -> int | None:
    """Moto da passagem mais recente do cliente (data_passagem, com
    criado_em de reserva; id desempata). Usada para resolver o contato do
    disparo selecionado que veio só com cliente_id: quem seleciona o
    cliente quer disparar pra ele, pela moto da última passagem dele.
    Sem passagem alguma, devolve None (o par segue (cliente, None))."""
    passagens = db.scalars(
        select(Passagem).where(Passagem.cliente_id == cliente_id)
    ).all()
    if not passagens:
        return None
    recente = max(passagens,
                  key=lambda p: (p.data_passagem or p.criado_em, p.id))
    return recente.motocicleta_id


@router.post("/whatsapp/disparos/selecionados", status_code=201)
def whatsapp_disparar_selecionados(payload: WhatsAppDisparoSelecionados, db: Session = Depends(get_db)):
    """Enfileira e processa apenas o lote explícito; nunca a fila global.

    O envio real é governado pelas flags da configuração (ver
    motivos_bloqueio no serviço): sem todas elas, o lote é só simulado.
    """
    _validar_janela(payload.dias_min, payload.dias_max)
    contatos = sorted({(c.cliente_id, c.motocicleta_id or 0) for c in payload.contatos})
    selecao = json.dumps([payload.dias_min, payload.dias_max, contatos,
                          bool(payload.ignorar_opt_in)])
    chave = str(payload.idempotencia)
    lote = LoteDisparoWhatsApp(idempotencia=chave, selecao=selecao, resultado="{}")
    db.add(lote)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        anterior = db.get(LoteDisparoWhatsApp, chave)
        if anterior is None:
            raise
        if anterior.selecao != selecao:
            raise HTTPException(409, "Esta chave de disparo já pertence a outra seleção")
        return json.loads(anterior.resultado)

    pares = set()
    for c, m in contatos:
        if m:
            # Contato com moto explícita: par exato, como sempre.
            pares.add((c, m))
        else:
            # Contato só com cliente_id: resolve a moto da passagem mais
            # recente do cliente — UM par por cliente nesse caminho. Sem
            # passagem alguma, mantém (cliente, None), que segue
            # inelegível na elegibilidade (não há passagem na janela).
            pares.add((c, _moto_da_passagem_mais_recente(db, c)))
    itens = whatsapp_service.listar_elegiveis(
        db, dias_min=payload.dias_min, dias_max=payload.dias_max,
        cliente_ids=sorted({c for c, _ in contatos}), limite=len(contatos), selecao=pares,
        ignorar_opt_in=bool(payload.ignorar_opt_in),
    )
    criadas, duplicadas = whatsapp_service.criar_fila(
        db, itens, permitir_sem_opt_in=bool(payload.ignorar_opt_in))
    cfg = settings()
    for mensagem in criadas:
        whatsapp_service.enviar(db, mensagem, cfg=cfg)
    # Mensagens do lote incluídas sem opt-in (marcador na própria mensagem);
    # o whatsapp_opt_in dos clientes NÃO é alterado por este caminho.
    sem_opt_in = sum(1 for m in criadas if whatsapp_service.mensagem_sem_opt_in(m))
    resultado = {
        "modo_simulacao": not whatsapp_service.pode_enviar_real(cfg),
        "selecionadas": len(pares),
        "simuladas": sum(m.status == "SIMULADA" for m in criadas),
        "enviadas": sum(m.status == "ENVIADA" for m in criadas),
        "falhas": sum(m.status == "FALHA" for m in criadas),
        "ignoradas_duplicados": duplicadas, "inelegiveis": len(pares) - len(itens),
        "sem_opt_in": sem_opt_in,
    }
    lote.resultado = json.dumps(resultado)
    db.add(LogAuditoria(acao="WHATSAPP_DISPARO_SELECIONADOS",
                        entidade="mensagens_whatsapp", entidade_id=chave,
                        detalhe=lote.resultado))
    if payload.ignorar_opt_in:
        db.add(LogAuditoria(
            acao="WHATSAPP_DISPARO_SEM_OPT_IN", entidade="mensagens_whatsapp",
            entidade_id=chave,
            detalhe=json.dumps({
                "sem_opt_in": sem_opt_in, "criadas": len(criadas),
                "selecionadas": len(pares),
                "cliente_ids": sorted({c for c, _ in contatos}),
            })))
    db.commit()
    return resultado


@router.post("/whatsapp/fila/processar")
def whatsapp_fila_processar(payload: WhatsAppProcessarRequest | None = None,
                            db: Session = Depends(get_db)):
    """Processa AGENDADA vencidas com a configuração real: sem todas as
    flags do envio real, o serviço apenas simula (nada sai)."""
    resumo = whatsapp_service.processar_fila(db, limite=(payload.limite if payload else 100), cfg=settings())
    db.add(LogAuditoria(acao="WHATSAPP_FILA_PROCESSAR", entidade="mensagens_whatsapp",
                        entidade_id="lote", detalhe=str(resumo)))
    db.commit()
    return resumo


@router.get("/whatsapp/fila")
def whatsapp_fila(status: str | None = None, limite: int = 100, db: Session = Depends(get_db)):
    consulta = select(MensagemWhatsApp).order_by(MensagemWhatsApp.criado_em.desc(), MensagemWhatsApp.id.desc())
    if status:
        status = status.upper()
        if status not in whatsapp_service.STATUS_VALIDOS:
            raise HTTPException(422, f"Status inválido; use um de {sorted(whatsapp_service.STATUS_VALIDOS)}")
        consulta = consulta.where(MensagemWhatsApp.status == status)
    mensagens = db.scalars(consulta.limit(max(1, min(limite, 500)))).all()
    return {"total": len(mensagens), "itens": [_mensagem_whatsapp_dict(m) for m in mensagens]}


@router.get("/whatsapp/respostas")
def whatsapp_respostas(limite: int = 100, db: Session = Depends(get_db)):
    """Respostas de clientes recebidas pelo webhook do WhatsApp, da
    mais nova para a mais antiga (painel "Respostas dos clientes").
    Somente leitura — gravação e regras em
    app/services/respostas_whatsapp.py."""
    itens = respostas_service.listar_respostas(db, limite=limite)
    return {"total": len(itens), "itens": itens}


@router.post("/clientes/{cliente_id}/whatsapp-optin")
def cliente_whatsapp_optin(cliente_id: int, payload: WhatsAppOptInRequest | None = None,
                           db: Session = Depends(get_db)):
    cliente = db.get(Cliente, cliente_id)
    if not cliente:
        raise HTTPException(404, "Cliente não encontrado")
    if payload and payload.telefone:
        if not whatsapp_service.normalizar_telefone_br(payload.telefone):
            raise HTTPException(422, "Telefone BR inválido")
        cliente.telefone = payload.telefone
    if payload and payload.telefone2:
        if not whatsapp_service.normalizar_telefone_br(payload.telefone2):
            raise HTTPException(422, "Segundo contato (telefone2) BR inválido")
        cliente.telefone2 = payload.telefone2
    cliente.whatsapp_opt_in = True
    cliente.whatsapp_opt_out_em = None
    db.add(LogAuditoria(acao="WHATSAPP_OPTIN", entidade="cliente", entidade_id=str(cliente.id)))
    db.commit(); db.refresh(cliente)
    return {"cliente_id": cliente.id, "whatsapp_opt_in": cliente.whatsapp_opt_in,
            "whatsapp_opt_out_em": None,
            "telefone_normalizado": whatsapp_service.normalizar_telefone_br(cliente.telefone),
            "telefone2_normalizado": whatsapp_service.normalizar_telefone_br(cliente.telefone2)}


@router.post("/clientes/{cliente_id}/whatsapp-optout")
def cliente_whatsapp_optout(cliente_id: int, payload: WhatsAppOptOutRequest | None = None,
                            db: Session = Depends(get_db)):
    cliente = db.get(Cliente, cliente_id)
    if not cliente:
        raise HTTPException(404, "Cliente não encontrado")
    cliente.whatsapp_opt_in = False
    cliente.whatsapp_opt_out_em = datetime.utcnow()
    db.add(LogAuditoria(acao="WHATSAPP_OPTOUT", entidade="cliente", entidade_id=str(cliente.id),
                        detalhe=(payload.motivo if payload else None)))
    db.commit(); db.refresh(cliente)
    return {"cliente_id": cliente.id, "whatsapp_opt_in": cliente.whatsapp_opt_in,
            "whatsapp_opt_out_em": cliente.whatsapp_opt_out_em.isoformat()}


@router.get("/webhooks/whatsapp")
def whatsapp_webhook_verificar(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    """Verificação do webhook da Meta: devolve hub.challenge se o token bate."""
    cfg = settings()
    if (hub_mode == "subscribe" and cfg.whatsapp_verify_token and hub_verify_token
            and hmac.compare_digest(hub_verify_token, cfg.whatsapp_verify_token)
            and hub_challenge is not None):
        return PlainTextResponse(hub_challenge)
    logger.warning("Webhook WhatsApp: verificação recusada (mode=%s)", hub_mode)
    raise HTTPException(403, "Verificação do webhook recusada")


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook_eventos(request: Request, db: Session = Depends(get_db)):
    """Stub seguro de eventos: atualiza status só de provider_message_id
    conhecido, sem regredir status (LIDA não volta p/ ENTREGUE etc.).
    Se WHATSAPP_APP_SECRET estiver definido, exige X-Hub-Signature-256 válida.
    Mensagens recebidas são SALVAS como RespostaWhatsApp (sem resposta
    automática) — ver app/services/respostas_whatsapp.py: vínculo com o
    cliente pelo telefone (telefone2 primeiro), vínculo com a mensagem
    respondida e opt-out automático quando a resposta é "SAIR".
    """
    corpo = await request.body()
    cfg = settings()
    if cfg.whatsapp_app_secret:
        assinatura = request.headers.get("x-hub-signature-256", "")
        esperado = "sha256=" + hmac.new(
            cfg.whatsapp_app_secret.encode("utf-8"), corpo, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(assinatura, esperado):
            logger.warning("Webhook WhatsApp: assinatura inválida, evento descartado")
            raise HTTPException(403, "Assinatura inválida")
    try:
        dados = json.loads(corpo.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "JSON inválido")

    mapa_status = {"sent": "ENVIADA", "delivered": "ENTREGUE", "read": "LIDA", "failed": "FALHA"}
    ordem = {"RASCUNHO": 0, "AGENDADA": 1, "SIMULADA": 1, "FALHA": 2,
             "ENVIADA": 3, "ENTREGUE": 4, "LIDA": 5}
    atualizadas = recebidas = salvas = 0
    for entry in dados.get("entry") or []:
        for change in entry.get("changes") or []:
            valor = change.get("value") or {}
            for evento in valor.get("statuses") or []:
                provider_id = evento.get("id")
                novo = mapa_status.get(str(evento.get("status", "")).lower())
                if not provider_id or not novo:
                    continue
                mensagem = db.scalar(select(MensagemWhatsApp).where(
                    MensagemWhatsApp.provider_message_id == provider_id))
                if mensagem is None:
                    logger.info("Webhook WhatsApp: status p/ id desconhecido ignorado")
                    continue
                if ordem.get(novo, 0) >= ordem.get(mensagem.status, 0):
                    mensagem.status = novo
                    if novo == "FALHA":
                        mensagem.erro = str(evento.get("errors") or "Falha reportada pela Meta")[:500]
                    atualizadas += 1
            for recebida in valor.get("messages") or []:
                recebidas += 1
                # Salva a resposta (idempotente por wamid); o conteúdo só
                # é usado para vincular/opt-out, nunca respondido sozinho.
                try:
                    if respostas_service.salvar_resposta(db, recebida) is not None:
                        salvas += 1
                except Exception:  # um evento ruim não derruba o webhook
                    logger.warning("Webhook WhatsApp: falha ao salvar resposta",
                                   exc_info=True)
                logger.info("Webhook WhatsApp: mensagem recebida type=%s",
                            recebida.get("type"))
    if atualizadas or salvas:
        db.commit()
    logger.info("Webhook WhatsApp: atualizadas=%s recebidas=%s salvas=%s",
                atualizadas, recebidas, salvas)
    return {"status": "ok", "atualizadas": atualizadas, "recebidas": recebidas,
            "respostas_salvas": salvas}
