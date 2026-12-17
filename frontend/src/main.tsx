import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const api = '/api/v1';
const paginas = ['Dashboard', 'Clientes', 'Motocicletas', 'Passagens', 'Segmentação', 'Campanhas', 'Agenda'] as const;
type Pagina = typeof paginas[number];

async function buscar(caminho: string) {
  const resposta = await fetch(api + caminho);
  if (!resposta.ok) throw new Error(await mensagemErro(resposta));
  return resposta.json();
}

async function enviar(caminho: string, dados: Record<string, unknown>) {
  const resposta = await fetch(api + caminho, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(dados),
  });
  if (!resposta.ok) throw new Error(await mensagemErro(resposta));
  return resposta.json();
}

async function mensagemErro(resposta: Response) {
  try {
    const dados = await resposta.json();
    return dados.detail || 'Não foi possível concluir a operação.';
  } catch {
    return 'Não foi possível concluir a operação.';
  }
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

function App() {
  const [pagina, setPagina] = useState<Pagina>('Dashboard');
  const [resumo, setResumo] = useState<Record<string, number>>({});
  const [dias, setDias] = useState(90);
  const [inativos, setInativos] = useState<any[]>([]);
  const [clientes, setClientes] = useState<any[]>([]);
  const [motocicletas, setMotocicletas] = useState<any[]>([]);
  const [passagens, setPassagens] = useState<any[]>([]);
  const [campanhas, setCampanhas] = useState<any[]>([]);
  const [agenda, setAgenda] = useState<any[]>([]);
  const [busca, setBusca] = useState('');
  const [erro, setErro] = useState('');
  const [sucesso, setSucesso] = useState('');
  const [carregando, setCarregando] = useState(false);
  const [formCliente, setFormCliente] = useState({ nome: '', telefone: '', codigo_origem: '' });
  const [formMoto, setFormMoto] = useState({ cliente_id: '', modelo: '', placa: '', chassi: '' });
  const [formPassagem, setFormPassagem] = useState({ cliente_id: '', faturamento: '' });
  const [formCampanha, setFormCampanha] = useState({ nome: '', objetivo: '' });
  const [formAgenda, setFormAgenda] = useState({ cliente_id: '', data_hora: '', tipo_servico: '' });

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
      if (pagina === 'Campanhas') setCampanhas(await buscar('/campanhas'));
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
          <div><small>CRM DE CHAMAMENTO</small><h1>{pagina === 'Dashboard' ? 'Dashboard gerencial' : pagina}</h1></div>
          <span>Disparos reais: bloqueados</span>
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
            <form className="form" onSubmit={(e) => { e.preventDefault(); executar(() => enviar('/clientes', { nome: formCliente.nome, telefone: formCliente.telefone || null, codigo_origem: formCliente.codigo_origem || null }), 'Cliente cadastrado com sucesso.', () => setFormCliente({ nome: '', telefone: '', codigo_origem: '' })); }}>
              <h2>Novo cliente</h2>
              <label>Nome<input required value={formCliente.nome} onChange={(e) => setFormCliente({ ...formCliente, nome: e.target.value })} /></label>
              <label>Telefone<input value={formCliente.telefone} onChange={(e) => setFormCliente({ ...formCliente, telefone: e.target.value })} /></label>
              <label>Código de origem<input value={formCliente.codigo_origem} onChange={(e) => setFormCliente({ ...formCliente, codigo_origem: e.target.value })} /></label>
              <button className="primary" type="submit">Cadastrar cliente</button>
            </form>
            <div className="toolbar">
              <label>Buscar cliente<input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Digite o nome" /></label>
              <button className="primary" type="button" onClick={() => carregar()}>Buscar</button>
            </div>
            <Tabela colunas={['Código', 'Cliente', 'Contato', 'Código de origem']} linhas={clientes.map((cliente) => [cliente.id, cliente.nome, texto(cliente.telefone), texto(cliente.codigo_origem)])} />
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

        {pagina === 'Campanhas' && (
          <div className="panel">
            <p className="notice">As campanhas são salvas como rascunho. Nenhum disparo real é enviado.</p>
            <form className="form" onSubmit={(e) => { e.preventDefault(); executar(() => enviar('/campanhas', formCampanha), 'Campanha criada como rascunho.', () => setFormCampanha({ nome: '', objetivo: '' })); }}>
              <h2>Nova campanha</h2>
              <label>Nome<input required value={formCampanha.nome} onChange={(e) => setFormCampanha({ ...formCampanha, nome: e.target.value })} /></label>
              <label>Objetivo<input required value={formCampanha.objetivo} onChange={(e) => setFormCampanha({ ...formCampanha, objetivo: e.target.value })} /></label>
              <button className="primary" type="submit">Salvar rascunho</button>
            </form>
            <Tabela colunas={['Campanha', 'Objetivo', 'Status', 'Criada em']} linhas={campanhas.map((campanha) => [campanha.nome, campanha.objetivo, campanha.status, dataHora(campanha.criado_em)])} />
          </div>
        )}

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
