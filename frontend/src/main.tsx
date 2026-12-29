import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const api = '/api/v1';
const paginas = ['Dashboard', 'Clientes', 'Motocicletas', 'Passagens', 'Segmentação', 'Campanhas', 'Agenda'] as const;
type Pagina = typeof paginas[number];

async function buscar(caminho: string) {
  const resposta = await fetch(api + caminho);
  if (!resposta.ok) throw await erroResposta(resposta);
  return resposta.json();
}

async function enviar(caminho: string, dados: Record<string, unknown>) {
  const resposta = await fetch(api + caminho, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(dados),
  });
  if (!resposta.ok) throw await erroResposta(resposta);
  return resposta.json();
}

async function mensagemErro(resposta: Response) {
  try {
    const dados = await resposta.json();
    if (typeof dados.detail === 'string') return dados.detail;
    if (Array.isArray(dados.detail)) {
      const mensagens = dados.detail.map((item: any) => item?.msg).filter(Boolean);
      if (mensagens.length) return mensagens.join(' ');
    }
    return dados.mensagem || dados.message || 'Não foi possível concluir a operação.';
  } catch {
    return 'Não foi possível concluir a operação.';
  }
}

async function erroResposta(resposta: Response) {
  const erro = new Error(await mensagemErro(resposta)) as Error & { status?: number };
  erro.status = resposta.status;
  return erro;
}

/** True quando o endpoint ainda não existe neste deploy (backend WhatsApp pendente). */
function endpointIndisponivel(erro: unknown) {
  const status = (erro as { status?: number } | null)?.status;
  return status === 404 || status === 405 || status === 501;
}

function texto(valor: unknown) {
  return valor === null || valor === undefined || valor === '' ? '—' : String(valor);
}

function dataHora(valor: unknown) {
  if (!valor) return '—';
  const data = new Date(String(valor));
  return Number.isNaN(data.getTime()) ? String(valor) : data.toLocaleString('pt-BR');
}

function Tabela({ colunas, linhas }: { colunas: string[]; linhas: React.ReactNode[][] }) {
  if (!linhas.length) return <p className="empty">Nenhum registro encontrado.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{colunas.map((coluna) => <th key={coluna}>{coluna}</th>)}</tr></thead>
        <tbody>{linhas.map((linha, indice) => <tr key={indice}>{linha.map((celula, posicao) => <td key={posicao}>{celula}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Campanhas / Lembretes de revisão via WhatsApp                       */
/* ------------------------------------------------------------------ */

const VARIAVEIS_TEMPLATE = ['{nome}', '{modelo}'] as const;

const TEMPLATE_PADRAO =
  'Olá, {nome}. Este é um lembrete da MOTOSHOW Yamaha: a revisão da sua {modelo} está próxima do prazo previsto no plano de manutenção.\nManter as revisões em dia preserva a garantia do motor da sua moto.\nVocê pode agendar a revisão pelo aplicativo BLU CLUB YAMAHA:\n1️⃣ Abra o aplicativo e cadastre sua moto na aba Minha Garagem\n2️⃣ Escolha a data e confirme o agendamento\nSe preferir, fale com nossa equipe pelo WhatsApp:\n📱 Vitória: (94) 98159-0001\n📱 Yasmin: (94) 98103-0022\n🏍️ MOTOSHOW YAMAHA';

const EXEMPLO_TEMPLATE: Record<string, string> = {
  nome: 'Maria',
  modelo: 'Factor 150',
};

/** Aceita resposta como lista direta ou objeto com a lista numa das chaves conhecidas. */
function listaDe(dados: any, chaves: string[]): any[] {
  if (Array.isArray(dados)) return dados;
  for (const chave of chaves) {
    if (Array.isArray(dados?.[chave])) return dados[chave];
  }
  return [];
}

/** Lê o primeiro campo preenchido entre os nomes alternativos conhecidos. */
function campo(item: any, chaves: string[]) {
  for (const chave of chaves) {
    const valor = item?.[chave];
    if (valor !== undefined && valor !== null && valor !== '') return valor;
  }
  return undefined;
}

/**
 * Deriva o modo de disparo dos campos REAIS de GET /whatsapp/status
 * (a API não devolve "modo"/"bloqueado": só pode_enviar_real, modo_simulacao
 * e motivos_bloqueio). Sem status (carregando/falha), presume BLOQUEADO.
 */
function derivarModoWa(status: any): 'ENVIO REAL' | 'SIMULAÇÃO' | 'BLOQUEADO' {
  if (status?.pode_enviar_real === true) return 'ENVIO REAL';
  if (status?.modo_simulacao === true) return 'SIMULAÇÃO';
  return 'BLOQUEADO';
}

/** Motivos de bloqueio do status, já unidos para exibição ('' quando não há). */
function motivosBloqueioWa(status: any): string {
  const motivos = status?.motivos_bloqueio;
  if (!Array.isArray(motivos)) return '';
  return motivos.map((motivo) => String(motivo)).filter(Boolean).join(' · ');
}

function dataCurta(valor: unknown) {
  if (!valor) return '—';
  const data = new Date(String(valor));
  return Number.isNaN(data.getTime()) ? String(valor) : data.toLocaleDateString('pt-BR');
}

/** Taxa 0..1 (ou null quando não há base) -> '12,3%' / '—'. */
function percentual(valor: unknown) {
  if (valor === null || valor === undefined || valor === '') return '—';
  const numero = Number(valor);
  if (!Number.isFinite(numero)) return '—';
  return `${(numero * 100).toFixed(1).replace('.', ',')}%`;
}

/** '2026-12' -> '12/2026'. */
function mesRotulo(valor: unknown) {
  const partes = String(valor ?? '').split('-');
  return partes.length === 2 ? `${partes[1]}/${partes[0]}` : texto(valor);
}

function nomeCliente(item: any) {
  return texto(campo(item, ['cliente_nome', 'nome', 'cliente']));
}

function telefoneCliente(item: any) {
  return texto(campo(item, ['telefone_destino', 'telefone', 'whatsapp', 'celular', 'contato']));
}

function telefone2Cliente(item: any) {
  return texto(campo(item, ['telefone2', 'telefone_alternativo', 'segundo_contato']));
}

function modeloMoto(item: any) {
  return texto(campo(item, ['modelo', 'motocicleta_modelo', 'moto_modelo', 'veiculo']));
}

function ultimaRevisao(item: any) {
  return campo(item, ['ultima_revisao', 'ultima_passagem', 'data_ultima_passagem', 'ultima_data']);
}

function diasSemRevisao(item: any) {
  const dias = campo(item, ['dias', 'dias_desde_ultima_passagem', 'dias_sem_passagem', 'dias_inativo']);
  if (dias !== undefined) return Number(dias);
  const data = ultimaRevisao(item);
  if (!data) return undefined;
  const diferenca = Date.now() - new Date(String(data)).getTime();
  return Number.isNaN(diferenca) ? undefined : Math.max(0, Math.floor(diferenca / 86400000));
}

function idElegivel(item: any, indice: number) {
  return `${item.cliente_id ?? item.id ?? indice}:${item.motocicleta_id ?? 'sem-moto'}`;
}

/** Substitui as variáveis do template pelos dados do cliente (preview local). */
function aplicarTemplate(template: string, item: any) {
  const valores: Record<string, string> = {
    nome: String(campo(item, ['cliente_nome', 'nome', 'cliente']) ?? 'cliente').split(' ')[0],
    modelo: String(campo(item, ['modelo', 'motocicleta_modelo', 'moto_modelo', 'veiculo']) ?? 'motocicleta'),
  };
  return template.replace(/\{(nome|modelo)\}/g, (_trecho, chave) => valores[chave] ?? '');
}

function BadgeStatus({ status }: { status: unknown }) {
  const rotulo = String(status ?? 'RASCUNHO').toUpperCase();
  const classe = ['RASCUNHO', 'AGENDADA', 'SIMULADA', 'ENVIADA', 'FALHA', 'PENDENTE', 'CANCELADA'].includes(rotulo)
    ? rotulo.toLowerCase()
    : 'rascunho';
  return <span className={`badge badge-${classe}`}>{rotulo}</span>;
}

function BalaoWhatsApp({ nome, telefone, mensagem, selo }: {
  nome: string;
  telefone?: string;
  mensagem: string;
  /** Selo do canto do balão. Sem selo explícito, mostra "PRÉVIA" (nada foi enviado). */
  selo?: { texto: string; classe: string };
}) {
  const seloFinal = selo ?? { texto: 'PRÉVIA', classe: 'badge-agendada' };
  return (
    <div className="wa-chat">
      <div className="wa-contato">
        <span className="wa-avatar" aria-hidden="true">{nome.trim().charAt(0).toUpperCase() || '?'}</span>
        <span>
          <b>{nome}</b>
          {telefone && <small>{telefone}</small>}
        </span>
        <span className={`badge ${seloFinal.classe}`}>{seloFinal.texto}</span>
      </div>
      <div className="wa-balao">
        <p>{mensagem}</p>
        <small>agora <span aria-hidden="true">✓✓</span></small>
      </div>
    </div>
  );
}

function PaginaCampanhas() {
  const [statusWa, setStatusWa] = useState<any>(null);
  const [statusIndisponivel, setStatusIndisponivel] = useState(false);
  const [nome, setNome] = useState('Lembrete de revisão');
  const [diasMin, setDiasMin] = useState('90');
  const [diasMax, setDiasMax] = useState('365');
  const [template, setTemplate] = useState(TEMPLATE_PADRAO);
  const [elegiveis, setElegiveis] = useState<any[]>([]);
  const [buscouElegiveis, setBuscouElegiveis] = useState(false);
  const [selecionados, setSelecionados] = useState<string[]>([]);
  const [previews, setPreviews] = useState<any[]>([]);
  const [fila, setFila] = useState<any[]>([]);
  const [filaIndisponivel, setFilaIndisponivel] = useState(false);
  const [campanhasSalvas, setCampanhasSalvas] = useState<any[]>([]);
  const [metricas, setMetricas] = useState<any>(null);
  const [metricasIndisponivel, setMetricasIndisponivel] = useState(false);
  const [respostas, setRespostas] = useState<any[] | null>(null);
  const [respostasIndisponivel, setRespostasIndisponivel] = useState(false);
  const [acaoEmCurso, setAcaoEmCurso] = useState('');
  const [erroWa, setErroWa] = useState('');
  const [avisoWa, setAvisoWa] = useState('');
  const [sucessoWa, setSucessoWa] = useState('');
  const templateRef = useRef<HTMLTextAreaElement>(null);
  const lote = useRef<{ selecao: string; chave: string } | null>(null);
  const disparando = useRef(false);
  /** true quando o usuário já mexeu nos dias: o status não sobrescreve a edição. */
  const diasEditados = useRef(false);

  const modo = derivarModoWa(statusWa);
  const envioRealLiberado = statusWa?.pode_enviar_real === true;
  const motivosBloqueio = motivosBloqueioWa(statusWa);
  const credenciais = campo(statusWa, ['credenciais_configuradas', 'credenciais', 'configurado']);
  const totalSimuladas = fila.filter((item) => String(item?.status ?? '').toUpperCase() === 'SIMULADA').length;
  const totalPendentes = fila.filter((item) =>
    ['RASCUNHO', 'AGENDADA', 'PENDENTE'].includes(String(item?.status ?? '').toUpperCase()),
  ).length;

  function limparMensagens() {
    setErroWa('');
    setAvisoWa('');
    setSucessoWa('');
  }

  async function carregarStatus() {
    try {
      const dados = await buscar('/whatsapp/status');
      setStatusWa(dados);
      setStatusIndisponivel(false);
      // Janela padrão do servidor (lembrete_dias_min/max), sem sobrescrever
      // valores que o usuário já tenha editado nos campos.
      if (!diasEditados.current) {
        const min = campo(dados, ['lembrete_dias_min']);
        const max = campo(dados, ['lembrete_dias_max']);
        if (min !== undefined) setDiasMin(String(min));
        if (max !== undefined) setDiasMax(String(max));
      }
    } catch (e) {
      setStatusWa(null);
      setStatusIndisponivel(true);
      if (!endpointIndisponivel(e)) {
        setAvisoWa('Não foi possível consultar o status do WhatsApp agora. Por segurança, considere os disparos reais bloqueados.');
      }
    }
  }

  async function carregarFila() {
    try {
      const dados = await buscar('/whatsapp/fila');
      setFila(listaDe(dados, ['fila', 'lembretes', 'itens', 'items']));
      setFilaIndisponivel(false);
    } catch (e) {
      setFila([]);
      setFilaIndisponivel(true);
      if (!endpointIndisponivel(e)) {
        setAvisoWa('Não foi possível carregar a fila de lembretes agora. Tente atualizar a página em instantes.');
      }
    }
  }

  async function carregarCampanhasSalvas() {
    try {
      setCampanhasSalvas(listaDe(await buscar('/campanhas'), ['campanhas', 'itens', 'items']));
    } catch {
      setCampanhasSalvas([]);
    }
  }

  async function carregarMetricas() {
    try {
      setMetricas(await buscar('/whatsapp/metricas'));
      setMetricasIndisponivel(false);
    } catch (e) {
      setMetricas(null);
      setMetricasIndisponivel(true);
      if (!endpointIndisponivel(e)) {
        setAvisoWa('Não foi possível carregar os resultados do chamamento agora. Tente atualizar a página em instantes.');
      }
    }
  }

  async function carregarRespostas() {
    try {
      const dados = await buscar('/whatsapp/respostas');
      setRespostas(listaDe(dados, ['itens', 'respostas', 'items']));
      setRespostasIndisponivel(false);
    } catch (e) {
      setRespostas(null);
      setRespostasIndisponivel(true);
      if (!endpointIndisponivel(e)) {
        setAvisoWa('Não foi possível carregar as respostas dos clientes agora. Tente atualizar a página em instantes.');
      }
    }
  }

  useEffect(() => {
    carregarStatus();
    carregarFila();
    carregarCampanhasSalvas();
    carregarMetricas();
    carregarRespostas();
  }, []);

  function inserirVariavel(variavel: string) {
    const area = templateRef.current;
    if (!area) {
      setTemplate((atual) => `${atual} ${variavel}`);
      return;
    }
    const inicio = area.selectionStart ?? template.length;
    const fim = area.selectionEnd ?? template.length;
    const novo = template.slice(0, inicio) + variavel + template.slice(fim);
    setTemplate(novo);
    requestAnimationFrame(() => {
      area.focus();
      area.setSelectionRange(inicio + variavel.length, inicio + variavel.length);
    });
  }

  function validarFormulario(exigirNome: boolean) {
    const min = Number(diasMin);
    const max = Number(diasMax);
    if (exigirNome && !nome.trim()) return 'Informe o nome da campanha.';
    if (!Number.isFinite(min) || !Number.isFinite(max) || min < 0 || max < 0) {
      return 'Informe os dias mínimos e máximos desde a última passagem.';
    }
    if (!Number.isInteger(min) || !Number.isInteger(max) || min >= max) return 'Informe dias inteiros, com o máximo maior que o mínimo.';
    if (!template.trim()) return 'Escreva a mensagem do lembrete.';
    return '';
  }

  function itensSelecionados() {
    return elegiveis.filter((item, indice) => selecionados.includes(idElegivel(item, indice)));
  }

  function payloadLembrete() {
    return {
      nome: nome.trim(),
      template,
      dias_min: Number(diasMin),
      dias_max: Number(diasMax),
      cliente_ids: itensSelecionados()
        .map((item) => Number(campo(item, ['cliente_id', 'id'])))
        .filter((id) => Number.isFinite(id)),
    };
  }

  async function verElegiveis() {
    limparMensagens();
    const problema = validarFormulario(false);
    if (problema) return setErroWa(problema);
    setAcaoEmCurso('elegiveis');
    try {
      const dados = await buscar(`/whatsapp/elegiveis?dias_min=${Number(diasMin)}&dias_max=${Number(diasMax)}`);
      const lista = listaDe(dados, ['elegiveis', 'clientes', 'itens', 'items']);
      setElegiveis(lista);
      setSelecionados([]);
      lote.current = null;
      setPreviews([]);
      setBuscouElegiveis(true);
      if (!lista.length) {
        setAvisoWa('Nenhum cliente elegível neste período. Lembre-se: só entram clientes com opt-in de WhatsApp e telefone válido.');
      }
    } catch (e) {
      setElegiveis([]);
      setSelecionados([]);
      setBuscouElegiveis(true);
      setAvisoWa(
        endpointIndisponivel(e)
          ? 'A consulta de público elegível ainda não está disponível neste deploy (endpoint /whatsapp/elegiveis pendente). Nenhuma mensagem foi enviada; tente novamente após a atualização do sistema.'
          : e instanceof Error
            ? e.message
            : 'Não foi possível consultar o público elegível.',
      );
    } finally {
      setAcaoEmCurso('');
    }
  }

  function previewsLocais() {
    return itensSelecionados().map((item) => ({
      nome: nomeCliente(item),
      telefone: telefoneCliente(item),
      mensagem: aplicarTemplate(template, item),
    }));
  }

  async function gerarPreviews() {
    limparMensagens();
    const problema = validarFormulario(false);
    if (problema) return setErroWa(problema);
    if (!selecionados.length) return setErroWa('Selecione ao menos um cliente elegível para gerar os previews.');
    setAcaoEmCurso('preview');
    try {
      const dados = await enviar('/whatsapp/lembretes/preview', payloadLembrete());
      const lista = listaDe(dados, ['previews', 'itens', 'items', 'lembretes', 'resultados']);
      const normalizados = lista.map((item) => ({
        nome: nomeCliente(item),
        telefone: telefoneCliente(item),
        mensagem: String(campo(item, ['mensagem', 'texto', 'preview', 'mensagem_renderizada', 'conteudo']) ?? ''),
      })).filter((item) => item.mensagem);
      setPreviews(normalizados.length ? normalizados : previewsLocais());
      setSucessoWa('Previews gerados. Confira as mensagens abaixo — nada foi enviado.');
    } catch (e) {
      if (endpointIndisponivel(e)) {
        setPreviews(previewsLocais());
        setAvisoWa('O endpoint de preview ainda não está disponível neste deploy, então os previews foram gerados localmente a partir do template. Nenhuma mensagem foi enviada.');
      } else {
        setErroWa(e instanceof Error ? e.message : 'Não foi possível gerar os previews.');
      }
    } finally {
      setAcaoEmCurso('');
    }
  }

  async function salvarNaFila() {
    limparMensagens();
    const problema = validarFormulario(true);
    if (problema) return setErroWa(problema);
    if (!selecionados.length) return setErroWa('Selecione ao menos um cliente elegível para salvar na fila.');
    setAcaoEmCurso('salvar');
    try {
      const dados = await enviar('/whatsapp/lembretes', payloadLembrete());
      const criados = campo(dados, ['criados', 'total', 'quantidade', 'inseridos']);
      const quantidade = criados !== undefined ? Number(criados) : selecionados.length;
      // A resposta informa o modo vigente no servidor; usa ele, com o status da página de reserva.
      const emSimulacao = typeof dados?.modo_simulacao === 'boolean' ? dados.modo_simulacao : !envioRealLiberado;
      setSucessoWa(
        emSimulacao
          ? `${quantidade} lembrete(s) salvo(s) na fila em modo simulação. Nenhum disparo real foi feito — neste modo, processar a fila só simula os envios.`
          : `${quantidade} lembrete(s) salvo(s) na fila. Nada foi enviado ainda: o envio real acontece ao processar a fila.`,
      );
      await carregarFila();
      await carregarCampanhasSalvas();
    } catch (e) {
      if (endpointIndisponivel(e)) {
        setAvisoWa('Salvar na fila ainda não está disponível neste deploy (endpoint /whatsapp/lembretes pendente). Nada foi salvo nem enviado.');
      } else {
        setErroWa(e instanceof Error ? e.message : 'Não foi possível salvar os lembretes na fila.');
      }
    } finally {
      setAcaoEmCurso('');
    }
  }

  async function dispararSelecionados() {
    if (disparando.current) return;
    limparMensagens();
    const problema = validarFormulario(false);
    if (problema) return setErroWa(problema);
    const contatos = itensSelecionados().map((item) => ({
      cliente_id: Number(item.cliente_id),
      motocicleta_id: item.motocicleta_id == null ? null : Number(item.motocicleta_id),
    }));
    if (!contatos.length || contatos.some((item) => !Number.isInteger(item.cliente_id) || item.cliente_id < 1)) {
      return setErroWa('Selecione ao menos um contato elegível para o disparo.');
    }
    if (!window.confirm(
      envioRealLiberado
        ? `ATENÇÃO — ENVIO REAL: as mensagens serão ENVIADAS DE VERDADE pelo WhatsApp para os ${contatos.length} cliente(s) selecionado(s). Confirma o envio?`
        : `Simular o disparo dos ${contatos.length} item(ns) selecionado(s) com o modelo padrão? Nenhuma mensagem real será enviada.`,
    )) return;
    const payload = { contatos, dias_min: Number(diasMin), dias_max: Number(diasMax) };
    const selecao = JSON.stringify(payload);
    disparando.current = true;
    setAcaoEmCurso('disparar');
    try {
      if (!lote.current || lote.current.selecao !== selecao) {
        lote.current = { selecao, chave: crypto.randomUUID() };
      }
      const dados = await enviar('/whatsapp/disparos/selecionados', { ...payload, idempotencia: lote.current.chave });
      // Reflete o resultado real do lote devolvido pela API (contagens e modo).
      const foiReal = dados?.modo_simulacao === false;
      const partes: string[] = [];
      if (foiReal || Number(dados?.enviadas) > 0) partes.push(`${dados?.enviadas ?? 0} enviada(s) de verdade`);
      if (!foiReal || Number(dados?.simuladas) > 0) partes.push(`${dados?.simuladas ?? 0} simulada(s)`);
      partes.push(
        `${dados?.inelegiveis ?? 0} inelegível(is)`,
        `${dados?.ignoradas_duplicados ?? 0} duplicado(s)`,
        `${dados?.falhas ?? 0} falha(s)`,
      );
      setSucessoWa(
        `Resultado do lote: ${partes.join(', ')}.${foiReal ? ' As mensagens foram enviadas de verdade aos clientes.' : ' Nenhuma mensagem real foi enviada.'}`,
      );
      setSelecionados([]);
      await carregarFila();
    } catch (e) {
      setErroWa(
        e instanceof Error
          ? e.message
          : envioRealLiberado
            ? 'Não foi possível concluir o disparo. Tente novamente com a mesma seleção.'
            : 'Não foi possível concluir a simulação. Tente novamente com a mesma seleção.',
      );
    } finally {
      disparando.current = false;
      setAcaoEmCurso('');
    }
  }

  async function processarFila() {
    limparMensagens();
    setAcaoEmCurso('processar');
    try {
      const dados = await enviar('/whatsapp/fila/processar', {});
      // Reflete o resumo real devolvido pela API (processadas/enviadas/simuladas/falhas/modo).
      const foiReal = typeof dados?.modo_simulacao === 'boolean' ? dados.modo_simulacao === false : envioRealLiberado;
      const processadas = campo(dados, ['processadas', 'processados', 'total', 'quantidade']);
      const total = processadas !== undefined ? Number(processadas) : 0;
      setSucessoWa(
        foiReal
          ? `Fila processada com ENVIO REAL: ${total} lembrete(s) processado(s) — ${Number(dados?.enviadas ?? 0)} enviado(s) de verdade, ${Number(dados?.falhas ?? 0)} falha(s).`
          : `Fila processada em simulação: ${total} lembrete(s) processado(s) — ${Number(dados?.simuladas ?? 0)} simulado(s), ${Number(dados?.falhas ?? 0)} falha(s). Nenhuma mensagem real foi enviada.`,
      );
      await carregarFila();
      await carregarStatus();
      await carregarMetricas();
      await carregarRespostas();
    } catch (e) {
      if (endpointIndisponivel(e)) {
        setAvisoWa('O processamento da fila ainda não está disponível neste deploy (endpoint /whatsapp/fila/processar pendente). Nada foi enviado.');
      } else {
        setErroWa(e instanceof Error ? e.message : 'Não foi possível processar a fila.');
      }
    } finally {
      setAcaoEmCurso('');
    }
  }

  const todosSelecionados = elegiveis.length > 0 && selecionados.length === elegiveis.length;

  return (
    <>
      <p className="notice-warn" role="note">
        {envioRealLiberado ? (
          <>
            <b>Central de lembretes de revisão — ENVIO REAL ativo.</b> As mensagens são enviadas de verdade pelo
            WhatsApp. Só entram no público clientes com <b>opt-in</b> (autorização para receber mensagens) e
            telefone válido.
          </>
        ) : modo === 'SIMULAÇÃO' ? (
          <>
            <b>Central de lembretes de revisão — modo simulação.</b> Nenhum disparo real é feito neste modo: os
            envios são apenas simulados. Só entram no público clientes com <b>opt-in</b> (autorização para receber
            mensagens) e telefone válido.
          </>
        ) : (
          <>
            <b>Central de lembretes de revisão — disparos bloqueados.</b>{' '}
            {statusIndisponivel
              ? 'Não foi possível consultar o status do WhatsApp agora; por segurança, os disparos reais são tratados como bloqueados. '
              : motivosBloqueio
                ? `Motivos do bloqueio: ${motivosBloqueio}. `
                : 'O envio real não está liberado no servidor. '}
            Só entram no público clientes com <b>opt-in</b> (autorização para receber mensagens) e telefone válido.
          </>
        )}
      </p>
      {erroWa && <p className="error" role="alert">{erroWa}</p>}
      {avisoWa && <p className="notice-warn" role="status">{avisoWa}</p>}
      {sucessoWa && <p className="success" role="status">{sucessoWa}</p>}

      <div className="cards">
        <article>
          <small>Modo do WhatsApp</small>
          <b className="card-valor-texto">{statusIndisponivel ? 'INDISPONÍVEL*' : statusWa ? modo : 'VERIFICANDO…'}</b>
          <span className="card-detalhe">
            {statusIndisponivel
              ? '*Status indisponível neste momento; por segurança, os disparos reais são tratados como bloqueados.'
              : envioRealLiberado
                ? 'Envio real habilitado no servidor: as mensagens saem de verdade pelo WhatsApp.'
                : modo === 'SIMULAÇÃO'
                  ? 'Servidor em modo simulação: nenhum envio real é feito.'
                  : motivosBloqueio
                    ? `Bloqueado: ${motivosBloqueio}`
                    : 'Envio real não liberado no servidor.'}
          </span>
        </article>
        <article>
          <small>Disparos reais</small>
          <b className="card-valor-texto">{envioRealLiberado ? 'Liberados' : 'Bloqueados'}</b>
          <span className="card-detalhe">
            {envioRealLiberado
              ? 'Envio real habilitado no servidor.'
              : modo === 'SIMULAÇÃO'
                ? 'Servidor em modo simulação — nenhum envio real é feito.'
                : 'Nada sai daqui sem credenciais e aprovação.'}
          </span>
        </article>
        <article>
          <small>Credenciais</small>
          <b className="card-valor-texto">
            {credenciais === true ? 'Configuradas' : credenciais === false ? 'Não configuradas' : 'Não informadas'}
          </b>
          <span className="card-detalhe">Necessárias para qualquer envio real futuro.</span>
        </article>
        <article>
          <small>Fila de lembretes</small>
          <b>{fila.length}</b>
          <span className="card-detalhe">{totalPendentes} pendente(s) · {totalSimuladas} simulada(s)</span>
        </article>
        <article>
          <small>Opt-in</small>
          <b className="card-valor-texto">Obrigatório</b>
          <span className="card-detalhe">Sem autorização do cliente, ele não entra no público.</span>
        </article>
      </div>

      <div className="panel">
        <h2>Novo lembrete de revisão</h2>
        <div className="wa-grid">
          <div className="wa-form">
            <label>Nome da campanha
              <input value={nome} onChange={(e) => setNome(e.target.value)} placeholder="Ex.: Lembrete de revisão — 150 dias" />
            </label>
            <div className="wa-dias">
              <label>Dias mínimos desde a última passagem
                <input type="number" min="0" value={diasMin} onChange={(e) => { diasEditados.current = true; setDiasMin(e.target.value); }} />
              </label>
              <label>Dias máximos desde a última passagem
                <input type="number" min="0" value={diasMax} onChange={(e) => { diasEditados.current = true; setDiasMax(e.target.value); }} />
              </label>
            </div>
            <label>Mensagem (template)
              <textarea
                ref={templateRef}
                rows={12}
                value={template}
                onChange={(e) => setTemplate(e.target.value)}
                placeholder="Escreva a mensagem usando as variáveis abaixo"
              />
            </label>
            <div className="chips" aria-label="Variáveis disponíveis">
              <span>Variáveis:</span>
              {VARIAVEIS_TEMPLATE.map((variavel) => (
                <button key={variavel} type="button" className="chip" onClick={() => inserirVariavel(variavel)}>
                  {variavel}
                </button>
              ))}
            </div>
            <div className="wa-acoes">
              <button className="primary" type="button" disabled={!!acaoEmCurso} onClick={verElegiveis}>
                {acaoEmCurso === 'elegiveis' ? 'Consultando…' : 'Ver público elegível'}
              </button>
              <button className="secondary" type="button" disabled={!!acaoEmCurso || !selecionados.length} onClick={gerarPreviews}>
                {acaoEmCurso === 'preview' ? 'Gerando…' : 'Gerar previews'}
              </button>
              <button className="secondary" type="button" disabled={!!acaoEmCurso || !selecionados.length} onClick={salvarNaFila}>
                {acaoEmCurso === 'salvar' ? 'Salvando…' : 'Salvar na fila'}
              </button>
            </div>
          </div>
          <div className="wa-exemplo">
            <small className="wa-exemplo-titulo">Exemplo da mensagem</small>
            <BalaoWhatsApp
              nome={EXEMPLO_TEMPLATE.nome}
              telefone="(94) 90000-0000"
              mensagem={aplicarTemplate(template || TEMPLATE_PADRAO, {
                nome: EXEMPLO_TEMPLATE.nome,
                modelo: EXEMPLO_TEMPLATE.modelo,
              })}
              selo={
                envioRealLiberado
                  ? { texto: 'ENVIO REAL', classe: 'badge-enviada' }
                  : modo === 'SIMULAÇÃO'
                    ? { texto: 'SIMULAÇÃO', classe: 'badge-simulada' }
                    : { texto: 'PRÉVIA', classe: 'badge-rascunho' }
              }
            />
          </div>
        </div>
      </div>

      <div className="panel">
        <h2>Público elegível{buscouElegiveis ? ` (${selecionados.length} de ${elegiveis.length} selecionado(s))` : ''}</h2>
        {elegiveis.length > 0 && (
          <button className="primary" type="button" disabled={!!acaoEmCurso || !selecionados.length} onClick={dispararSelecionados}>
            {acaoEmCurso === 'disparar'
              ? envioRealLiberado ? 'Enviando…' : 'Simulando…'
              : envioRealLiberado
                ? `Disparar selecionados (${selecionados.length}) · Envio real`
                : `Disparar selecionados (${selecionados.length}) · Simulação`}
          </button>
        )}
        {!buscouElegiveis && (
          <p className="empty">Defina o período acima e clique em “Ver público elegível”. Só aparecem clientes com opt-in.</p>
        )}
        {buscouElegiveis && !elegiveis.length && <p className="empty">Nenhum cliente elegível para exibir.</p>}
        {elegiveis.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>
                    <input
                      type="checkbox"
                      aria-label="Selecionar todos"
                      disabled={!!acaoEmCurso}
                      checked={todosSelecionados}
                      onChange={(e) =>
                        setSelecionados(e.target.checked ? elegiveis.map((item, indice) => idElegivel(item, indice)) : [])
                      }
                    />
                  </th>
                  <th>Cliente</th><th>Telefone</th><th>Segundo contato</th><th>Modelo</th><th>Última revisão</th><th>Dias</th><th>Preview</th>
                </tr>
              </thead>
              <tbody>
                {elegiveis.map((item, indice) => {
                  const id = idElegivel(item, indice);
                  const dias = diasSemRevisao(item);
                  return (
                    <tr key={id}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Selecionar ${nomeCliente(item)} · ${modeloMoto(item)}`}
                          disabled={!!acaoEmCurso}
                          checked={selecionados.includes(id)}
                          onChange={(e) =>
                            setSelecionados((atuais) =>
                              e.target.checked ? [...atuais, id] : atuais.filter((atual) => atual !== id),
                            )
                          }
                        />
                      </td>
                      <td>{nomeCliente(item)}</td>
                      <td>{telefoneCliente(item)}</td>
                      <td>{telefone2Cliente(item)}</td>
                      <td>{modeloMoto(item)}</td>
                      <td>{dataCurta(ultimaRevisao(item))}</td>
                      <td>{dias === undefined ? '—' : dias}</td>
                      <td className="celula-preview">
                        {texto(campo(item, ['preview', 'mensagem'])) === '—'
                          ? aplicarTemplate(template, item)
                          : String(campo(item, ['preview', 'mensagem']))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {previews.length > 0 && (
        <div className="panel">
          <h2>Previews das mensagens ({previews.length})</h2>
          <p className="notice">Assim a mensagem chegaria para cada cliente. Isto é só uma prévia — nada foi enviado ainda.</p>
          <div className="wa-previews">
            {previews.map((preview, indice) => (
              <BalaoWhatsApp key={indice} nome={preview.nome} telefone={preview.telefone} mensagem={preview.mensagem} />
            ))}
          </div>
        </div>
      )}

      <div className="panel">
        <div className="wa-fila-cabecalho">
          <h2>Fila de lembretes ({fila.length})</h2>
          <div className="wa-acoes">
            <button className="secondary" type="button" disabled={!!acaoEmCurso} onClick={() => { limparMensagens(); carregarFila(); }}>
              Atualizar fila
            </button>
            <button className="primary" type="button" disabled={!!acaoEmCurso || !fila.length} onClick={processarFila}>
              {acaoEmCurso === 'processar' ? 'Processando…' : envioRealLiberado ? 'Processar fila (envio real)' : 'Processar fila (simulação)'}
            </button>
          </div>
        </div>
        {filaIndisponivel && !fila.length && (
          <p className="empty">A fila ainda não está disponível neste deploy (endpoint /whatsapp/fila pendente). Assim que o backend for atualizado, os lembretes salvos aparecem aqui.</p>
        )}
        {!filaIndisponivel && !fila.length && <p className="empty">Nenhum lembrete na fila. Salve um público elegível para começar.</p>}
        {fila.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Cliente</th><th>Telefone</th><th>Campanha</th><th>Mensagem</th><th>Status</th><th>Criada em</th></tr>
              </thead>
              <tbody>
                {fila.map((item, indice) => {
                  const mensagem = String(campo(item, ['mensagem', 'texto', 'preview', 'template']) ?? '—');
                  return (
                    <tr key={String(campo(item, ['id']) ?? indice)}>
                      <td>{nomeCliente(item)}</td>
                      <td>{telefoneCliente(item)}</td>
                      <td>{texto(campo(item, ['campanha_nome', 'campanha', 'nome_campanha']))}</td>
                      <td className="celula-preview" title={mensagem}>{mensagem}</td>
                      <td><BadgeStatus status={item?.status} /></td>
                      <td>{dataHora(campo(item, ['criado_em', 'criada_em', 'agendado_para', 'agendada_para']))}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="panel">
        <div className="wa-fila-cabecalho">
          <h2>Resultados do chamamento</h2>
          <div className="wa-acoes">
            <button className="secondary" type="button" disabled={!!acaoEmCurso} onClick={() => { limparMensagens(); carregarMetricas(); }}>
              Atualizar resultados
            </button>
          </div>
        </div>
        {metricasIndisponivel && !metricas && (
          <p className="empty">Os resultados ainda não estão disponíveis neste deploy (endpoint /whatsapp/metricas pendente). Assim que o backend for atualizado, o retorno do chamamento aparece aqui.</p>
        )}
        {!metricas && !metricasIndisponivel && <p className="empty">Carregando resultados…</p>}
        {metricas && (
          <>
            <p className="notice">
              Retorno = cliente com nova passagem na oficina em até {Number(metricas.janela_dias ?? 60)} dias após o
              envio do lembrete. Mensagens simuladas não contam como enviadas.
            </p>
            <div className="cards">
              <article>
                <small>Elegíveis agora</small>
                <b>{metricas.funil?.elegiveis ?? 0}</b>
                <span className="card-detalhe">Na janela de chamamento, com opt-in e telefone válido.</span>
              </article>
              <article>
                <small>Mensagens na fila</small>
                <b>{metricas.funil?.enfileiradas ?? 0}</b>
                <span className="card-detalhe">Total de lembretes já criados na fila.</span>
              </article>
              <article>
                <small>Enviadas</small>
                <b>{metricas.funil?.enviadas ?? 0}</b>
                <span className="card-detalhe">Envios reais confirmados (simulação não conta).</span>
              </article>
              <article>
                <small>Entregues</small>
                <b>{metricas.funil?.entregues ?? 0}</b>
                <span className="card-detalhe">Com confirmação de entrega ou leitura da Meta.</span>
              </article>
              <article>
                <small>Retornaram</small>
                <b>{metricas.funil?.retornaram ?? 0}</b>
                <span className="card-detalhe">Com nova passagem dentro da janela após o envio.</span>
              </article>
              <article>
                <small>Taxa de retorno</small>
                <b className="card-valor-texto">{percentual(metricas.funil?.taxa_retorno)}</b>
                <span className="card-detalhe">Retornaram ÷ enviadas.</span>
              </article>
            </div>
            <Tabela
              colunas={['Grupo', 'Clientes', 'Retornaram', 'Taxa de retorno']}
              linhas={[
                ['Com lembrete', metricas.comparativo?.com_lembrete?.n ?? 0, metricas.comparativo?.com_lembrete?.retornaram ?? 0, percentual(metricas.comparativo?.com_lembrete?.taxa)],
                ['Sem lembrete', metricas.comparativo?.sem_lembrete?.n ?? 0, metricas.comparativo?.sem_lembrete?.retornaram ?? 0, percentual(metricas.comparativo?.sem_lembrete?.taxa)],
              ]}
            />
          </>
        )}
      </div>

      <div className="panel">
        <h2>Retorno mês a mês (linha de base)</h2>
        <p className="notice">
          Quem estava na janela de chamamento ({Number(campo(statusWa, ['lembrete_dias_min']) ?? 150)}–
          {Number(campo(statusWa, ['lembrete_dias_max']) ?? 400)} dias sem retornar) no início de cada mês e
          voltou naquele mês — mesmo sem nenhum disparo. É a comparação para saber se o chamamento está
          aumentando o retorno às oficinas.
        </p>
        {metricas ? (
          <Tabela
            colunas={['Mês', 'Elegíveis', 'Retornaram', 'Taxa de retorno']}
            linhas={(Array.isArray(metricas.serie_mensal) ? metricas.serie_mensal : []).map((item: any) => [
              mesRotulo(item.mes), item.elegiveis ?? 0, item.retornaram ?? 0, percentual(item.taxa),
            ])}
          />
        ) : (
          <p className="empty">Série mensal indisponível até o endpoint de métricas responder.</p>
        )}
      </div>

      <div className="panel">
        <div className="wa-fila-cabecalho">
          <h2>Respostas dos clientes</h2>
          <div className="wa-acoes">
            <button className="secondary" type="button" disabled={!!acaoEmCurso} onClick={() => { limparMensagens(); carregarRespostas(); }}>
              Atualizar
            </button>
          </div>
        </div>
        <p className="notice">
          O que os clientes responderam aos lembretes, da mais recente para a mais antiga. Quem responde
          <b> SAIR</b> sai do público na hora (opt-out automático) e aparece marcado na lista.
        </p>
        {respostasIndisponivel && !respostas && (
          <p className="empty">As respostas ainda não estão disponíveis neste deploy (endpoint /whatsapp/respostas pendente). Assim que o backend for atualizado, as respostas dos clientes aparecem aqui.</p>
        )}
        {!respostas && !respostasIndisponivel && <p className="empty">Carregando respostas…</p>}
        {respostas && respostas.length === 0 && (
          <p className="empty">Nenhuma resposta recebida ainda. Quando um cliente responder a um lembrete, a resposta aparece aqui.</p>
        )}
        {respostas && respostas.length > 0 && (
          <Tabela
            colunas={['Data/hora', 'Cliente', 'Telefone', 'Resposta']}
            linhas={respostas.map((item: any) => [
              dataHora(campo(item, ['recebida_em', 'criado_em'])),
              nomeCliente(item),
              telefoneCliente(item),
              item?.opt_out ? (
                <span><span className="badge badge-falha">SAIR — opt-out</span> {texto(item.texto)}</span>
              ) : (
                texto(campo(item, ['texto', 'mensagem', 'resposta']) ?? (item.tipo && item.tipo !== 'text' ? `(${item.tipo})` : ''))
              ),
            ])}
          />
        )}
      </div>

      {campanhasSalvas.length > 0 && (
        <div className="panel">
          <h2>Campanhas salvas</h2>
          <Tabela
            colunas={['Campanha', 'Objetivo', 'Status', 'Criada em']}
            linhas={campanhasSalvas.map((campanha) => [
              texto(campanha.nome),
              texto(campanha.objetivo),
              <BadgeStatus key="status" status={campanha.status} />,
              dataHora(campanha.criado_em),
            ])}
          />
        </div>
      )}
    </>
  );
}

function App() {
  const [pagina, setPagina] = useState<Pagina>('Dashboard');
  const [resumo, setResumo] = useState<Record<string, number>>({});
  const [dias, setDias] = useState(90);
  const [inativos, setInativos] = useState<any[]>([]);
  const [clientes, setClientes] = useState<any[]>([]);
  const [motocicletas, setMotocicletas] = useState<any[]>([]);
  const [passagens, setPassagens] = useState<any[]>([]);
  const [agenda, setAgenda] = useState<any[]>([]);
  const [busca, setBusca] = useState('');
  const [erro, setErro] = useState('');
  const [sucesso, setSucesso] = useState('');
  const [carregando, setCarregando] = useState(false);
  const [formCliente, setFormCliente] = useState({ nome: '', telefone: '', telefone2: '', codigo_origem: '' });
  const [formMoto, setFormMoto] = useState({ cliente_id: '', modelo: '', placa: '', chassi: '' });
  const [formPassagem, setFormPassagem] = useState({ cliente_id: '', faturamento: '' });
  const [formAgenda, setFormAgenda] = useState({ cliente_id: '', data_hora: '', tipo_servico: '' });
  /** Status do WhatsApp só para o selo do cabeçalho (mesma derivação da PaginaCampanhas). */
  const [statusWaApp, setStatusWaApp] = useState<any>(null);
  const [statusWaAppFalhou, setStatusWaAppFalhou] = useState(false);

  useEffect(() => {
    buscar('/whatsapp/status')
      .then((dados) => { setStatusWaApp(dados); setStatusWaAppFalhou(false); })
      .catch(() => { setStatusWaApp(null); setStatusWaAppFalhou(true); });
  }, []);

  async function carregarClientes(termo = busca) {
    const dados = await buscar('/clientes' + (termo.trim() ? `?q=${encodeURIComponent(termo.trim())}` : ''));
    setClientes(dados);
    return dados;
  }

  async function carregar() {
    setCarregando(true);
    setErro('');
    try {
      if (pagina === 'Dashboard' || pagina === 'Segmentação') {
        const [dadosResumo, dadosInativos] = await Promise.all([
          buscar('/segmentacoes/resumo'),
          buscar(`/segmentacoes/inativos?dias=${dias}`),
        ]);
        setResumo(dadosResumo);
        setInativos(dadosInativos);
      }
      if (pagina === 'Clientes' || pagina === 'Motocicletas' || pagina === 'Passagens' || pagina === 'Agenda') {
        await carregarClientes(pagina === 'Clientes' ? busca : '');
      }
      if (pagina === 'Motocicletas') setMotocicletas(await buscar('/motocicletas'));
      if (pagina === 'Passagens') setPassagens(await buscar('/passagens'));
      // Campanhas carrega os próprios dados (WhatsApp) com tratamento de erro local.
      if (pagina === 'Agenda') setAgenda(await buscar('/agendamentos'));
    } catch (e) {
      setErro(e instanceof Error ? e.message : 'Não foi possível carregar os dados do CRM.');
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => { carregar(); }, [pagina, dias]);

  async function executar(acao: () => Promise<unknown>, mensagem: string, limpar: () => void) {
    setErro('');
    setSucesso('');
    try {
      await acao();
      limpar();
      setSucesso(mensagem);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : 'Não foi possível concluir a operação.');
    }
  }

  const opcoesClientes = clientes.map((cliente) => (
    <option key={cliente.id} value={cliente.id}>{cliente.nome}</option>
  ));

  return (
    <main>
      <aside>
        <div className="brand">MOTOSHOW<small>CONTROLE DE OFICINA</small></div>
        <nav aria-label="Funções do CRM">
          {paginas.map((item) => (
            <button
              key={item}
              type="button"
              className={pagina === item ? 'active' : ''}
              aria-current={pagina === item ? 'page' : undefined}
              onClick={() => { setPagina(item); setErro(''); setSucesso(''); }}
            >
              {item}
            </button>
          ))}
        </nav>
      </aside>
      <section>
        <header>
          <div><small>CRM DE CHAMAMENTO</small><h1>{pagina === 'Dashboard' ? 'Dashboard gerencial' : pagina === 'Campanhas' ? 'Campanhas e lembretes WhatsApp' : pagina}</h1></div>
          <span>
            {!statusWaApp && !statusWaAppFalhou
              ? 'Disparos reais: verificando…'
              : derivarModoWa(statusWaApp) === 'ENVIO REAL'
                ? 'Disparos reais: liberados'
                : derivarModoWa(statusWaApp) === 'SIMULAÇÃO'
                  ? 'Disparos reais: bloqueados (simulação)'
                  : 'Disparos reais: bloqueados'}
          </span>
        </header>
        {erro && <p className="error" role="alert">{erro}</p>}
        {sucesso && <p className="success" role="status">{sucesso}</p>}
        {carregando && <p className="loading">Carregando…</p>}

        {(pagina === 'Dashboard' || pagina === 'Segmentação') && (
          <>
            <div className="cards">
              {[
                ['Clientes', resumo.total], ['Sem histórico', resumo.sem_historico],
                ['Inativos 30+', resumo['30']], ['Inativos 90+', resumo['90']],
                ['Inativos 180+', resumo['180']], ['Inativos 365+', resumo['365']],
              ].map(([nome, valor]) => <article key={String(nome)}><small>{nome}</small><b>{valor ?? 0}</b></article>)}
            </div>
            <div className="panel">
              <label>Período de inatividade
                <select value={dias} onChange={(e) => setDias(Number(e.target.value))}>
                  {[30, 60, 90, 180, 365].map((valor) => <option key={valor} value={valor}>{valor} dias</option>)}
                </select>
              </label>
              <Tabela
                colunas={['Cliente', 'Contato', 'Última passagem', 'Situação']}
                linhas={inativos.map((cliente) => [cliente.nome, texto(cliente.telefone), dataHora(cliente.ultima_passagem), cliente.situacao])}
              />
            </div>
          </>
        )}

        {pagina === 'Clientes' && (
          <div className="panel">
            <form className="form" onSubmit={(e) => { e.preventDefault(); executar(() => enviar('/clientes', { nome: formCliente.nome, telefone: formCliente.telefone || null, telefone2: formCliente.telefone2 || null, codigo_origem: formCliente.codigo_origem || null }), 'Cliente cadastrado com sucesso.', () => setFormCliente({ nome: '', telefone: '', telefone2: '', codigo_origem: '' })); }}>
              <h2>Novo cliente</h2>
              <label>Nome<input required value={formCliente.nome} onChange={(e) => setFormCliente({ ...formCliente, nome: e.target.value })} /></label>
              <label>Telefone principal<input value={formCliente.telefone} onChange={(e) => setFormCliente({ ...formCliente, telefone: e.target.value })} placeholder="(94) 99999-0000" /></label>
              <label>Segundo contato<input value={formCliente.telefone2} onChange={(e) => setFormCliente({ ...formCliente, telefone2: e.target.value })} placeholder="Telefone alternativo para chamamento" /></label>
              <label>Código de origem<input value={formCliente.codigo_origem} onChange={(e) => setFormCliente({ ...formCliente, codigo_origem: e.target.value })} /></label>
              <button className="primary" type="submit">Cadastrar cliente</button>
            </form>
            <div className="toolbar">
              <label>Buscar cliente<input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Digite o nome" /></label>
              <button className="primary" type="button" onClick={() => carregar()}>Buscar</button>
            </div>
            <Tabela colunas={['Código', 'Cliente', 'Telefone principal', 'Segundo contato', 'Código de origem']} linhas={clientes.map((cliente) => [cliente.id, cliente.nome, texto(cliente.telefone), texto(cliente.telefone2), texto(cliente.codigo_origem)])} />
          </div>
        )}

        {pagina === 'Motocicletas' && (
          <div className="panel">
            <form className="form" onSubmit={(e) => { e.preventDefault(); executar(() => enviar('/motocicletas', { cliente_id: Number(formMoto.cliente_id), modelo: formMoto.modelo || null, placa: formMoto.placa || null, chassi: formMoto.chassi || null }), 'Motocicleta cadastrada com sucesso.', () => setFormMoto({ cliente_id: '', modelo: '', placa: '', chassi: '' })); }}>
              <h2>Nova motocicleta</h2>
              <label>Cliente<select required value={formMoto.cliente_id} onChange={(e) => setFormMoto({ ...formMoto, cliente_id: e.target.value })}><option value="">Selecione</option>{opcoesClientes}</select></label>
              <label>Modelo<input value={formMoto.modelo} onChange={(e) => setFormMoto({ ...formMoto, modelo: e.target.value })} /></label>
              <label>Placa<input value={formMoto.placa} onChange={(e) => setFormMoto({ ...formMoto, placa: e.target.value })} /></label>
              <label>Chassi<input value={formMoto.chassi} onChange={(e) => setFormMoto({ ...formMoto, chassi: e.target.value })} /></label>
              <button className="primary" type="submit">Cadastrar motocicleta</button>
            </form>
            <Tabela colunas={['Cliente', 'Modelo', 'Placa', 'Chassi']} linhas={motocicletas.map((moto) => [texto(moto.cliente_nome), texto(moto.modelo), texto(moto.placa), texto(moto.chassi)])} />
          </div>
        )}

        {pagina === 'Passagens' && (
          <div className="panel">
            <form className="form" onSubmit={(e) => { e.preventDefault(); executar(() => enviar('/passagens', { cliente_id: Number(formPassagem.cliente_id), faturamento: formPassagem.faturamento ? Number(formPassagem.faturamento) : null }), 'Passagem registrada com sucesso.', () => setFormPassagem({ cliente_id: '', faturamento: '' })); }}>
              <h2>Nova passagem</h2>
              <label>Cliente<select required value={formPassagem.cliente_id} onChange={(e) => setFormPassagem({ ...formPassagem, cliente_id: e.target.value })}><option value="">Selecione</option>{opcoesClientes}</select></label>
              <label>Faturamento<input type="number" min="0" step="0.01" value={formPassagem.faturamento} onChange={(e) => setFormPassagem({ ...formPassagem, faturamento: e.target.value })} /></label>
              <button className="primary" type="submit">Registrar passagem</button>
            </form>
            <Tabela colunas={['Cliente', 'Data', 'Origem', 'Status', 'Faturamento']} linhas={passagens.map((passagem) => [texto(passagem.cliente_nome), dataHora(passagem.criado_em), texto(passagem.origem), texto(passagem.status), passagem.faturamento == null ? '—' : Number(passagem.faturamento).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })])} />
          </div>
        )}

        {pagina === 'Campanhas' && <PaginaCampanhas />}

        {pagina === 'Agenda' && (
          <div className="panel">
            <form className="form" onSubmit={(e) => { e.preventDefault(); executar(() => enviar('/agendamentos', { cliente_id: Number(formAgenda.cliente_id), data_hora: formAgenda.data_hora, tipo_servico: formAgenda.tipo_servico }), 'Agendamento criado com sucesso.', () => setFormAgenda({ cliente_id: '', data_hora: '', tipo_servico: '' })); }}>
              <h2>Novo agendamento</h2>
              <label>Cliente<select required value={formAgenda.cliente_id} onChange={(e) => setFormAgenda({ ...formAgenda, cliente_id: e.target.value })}><option value="">Selecione</option>{opcoesClientes}</select></label>
              <label>Data e hora<input required type="datetime-local" value={formAgenda.data_hora} onChange={(e) => setFormAgenda({ ...formAgenda, data_hora: e.target.value })} /></label>
              <label>Tipo de serviço<input required value={formAgenda.tipo_servico} onChange={(e) => setFormAgenda({ ...formAgenda, tipo_servico: e.target.value })} /></label>
              <button className="primary" type="submit">Agendar</button>
            </form>
            <Tabela colunas={['Cliente', 'Data e hora', 'Serviço', 'Status']} linhas={agenda.map((item) => [texto(item.cliente_nome), dataHora(item.data_hora), item.tipo_servico, item.status])} />
          </div>
        )}
      </section>
    </main>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
