"""Fila de consultas por chave à SEFAZ (somente consulta, nunca emite, cancela nem manifesta).

A fila guarda no banco (tabela fila_sefaz) as chaves que o usuário quer buscar e consulta uma por vez numa
thread. O limite é o MESMO dos scripts: no máximo 10 consultas a cada 65 minutos, 1 consulta por chave nesse
período e pausa de 65 minutos depois de um erro 656. Para isso a fila LÊ os mesmos arquivos de estado que o
Consultar-Chave.ps1 e o Coletar-SEFAZ.ps1 gravam (dados/sefaz-key-state.json e dados/sefaz-state.json).
O relógio e a função de consulta podem ser trocados (parâmetros agora e consultar) para os testes.
"""
from datetime import datetime, timedelta, timezone
import json
import os
import re
import shutil
import threading
from moinho.fiscal.importar import importar_resposta
from moinho.fiscal.nfe import ler_xml, _t
from moinho.fiscal import sefaz
from moinho.nucleo import backup
from moinho.nucleo.banco import ler_preferencia, transacao
from moinho.nucleo.chave import chave_nfe
from moinho.nucleo.config import DATA
from moinho.nucleo.registro import registrar

LIMITE_CONSULTAS = 10          # NÃO aumentar: é o limite local combinado
JANELA_MINUTOS = 65            # NÃO diminuir
ESPERA_FALHA_MINUTOS = 15      # nova tentativa depois de falha de rede ou do script
MAX_TEXTO = 200_000
MAX_CHAVES = 500
TOLERANCIA_RELOGIO = timedelta(minutes=5)     # diferença de relógio que ainda não é "mudou"
MAIOR_ESPERA_LINHA = timedelta(hours=72)      # maior intervalo de nova tentativa que a fila marca
RESPOSTA_ESTRAGADA = ('A resposta da SEFAZ veio estragada e não pôde ser lida. Ela ficou guardada neste computador. '
                      'Tente de novo mais tarde.')
ARQ_CHAVES = 'sefaz-key-state.json'
ARQ_LOTE = 'sefaz-state.json'
SEM_RMS = ('Falta marcar que as consultas foram combinadas com o RMS (Configurações). '
           'As chaves ficam guardadas na fila.')

_TRAVA_PASSO = threading.Lock()
_TRAVA_ESTADO = threading.RLock()      # reparo e acerto do arquivo de estado: um de cada vez
_ACORDAR = threading.Event()
_PARAR = threading.Event()
_THREAD = []


def agora_utc():
    """Hora atual (UTC, com fuso). É a função trocada pelos testes."""
    return datetime.now(timezone.utc)


def _texto_data(d):
    return d.astimezone(timezone.utc).isoformat(timespec='seconds')


def _data(texto):
    """Lê uma data ISO (a dos scripts tem 7 casas decimais). Devolve None se vazia ou ilegível."""
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(str(texto).strip())
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- limite (arquivos de estado dos scripts)
def _ler_estado(nome):
    """Conteúdo de um arquivo de estado ({} se não existe). Arquivo estragado levanta ValueError."""
    try:
        bruto = (DATA / nome).read_text(encoding='utf-8-sig')
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise ValueError(f'Não foi possível ler {nome}: {e}') from e
    try:
        dados = json.loads(bruto) if bruto.strip() else {}
    except ValueError as e:
        raise ValueError(f'O arquivo {nome} está ilegível') from e
    if not isinstance(dados, dict):
        raise ValueError(f'O arquivo {nome} está ilegível')
    return dados


def _lista(dados):
    """As consultas anotadas no estado, sempre como lista."""
    lista = dados.get('attempts') or []
    return [lista] if isinstance(lista, dict) else lista      # o PowerShell grava um item único como objeto


def _estado_chaves(arquivo):
    """O estado das consultas por chave; ValueError se zerado, cortado ou sem a pausa (o script exige)."""
    dados = json.loads(arquivo.read_bytes().decode('utf-8-sig'))
    if not (isinstance(dados, dict) and 'blockUntil' in dados and isinstance(_lista(dados), list)):
        raise ValueError(f'O arquivo {arquivo.name} está ilegível')
    return dados


def _segundo_cheio(d):
    """Arredonda para cima: a data gravada sem fração nunca encurta uma pausa."""
    return d.replace(microsecond=0) + timedelta(seconds=1) if d.microsecond else d


def _gravar_estado(nome, dados):
    """Troca o arquivo de estado de uma vez, deixando o anterior em .bak (como os scripts fazem)."""
    DATA.mkdir(parents=True, exist_ok=True)
    alvo, tmp = DATA / nome, DATA / (nome + '.tmp')
    if alvo.exists():
        shutil.copy2(alvo, DATA / (nome + '.bak'))
    with tmp.open('w', encoding='utf-8') as f:
        f.write(json.dumps(dados))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(alvo)


def _reparar_chaves(agora):
    """Arquivo zerado ou estragado: guarda o estragado e recria PELO LADO SEGURO (65 minutos de pausa).
    Do .bak aproveita as consultas e soma uma (pode faltar a última); sem .bak, a janela fica cheia."""
    alvo = DATA / ARQ_CHAVES
    alvo.replace(DATA / f'{ARQ_CHAVES}.estragado-{datetime.now():%Y%m%d-%H%M%S-%f}')
    agora = _segundo_cheio(agora)
    ate = _texto_data(agora + timedelta(minutes=JANELA_MINUTOS))
    consulta = {'key': '', 'at': _texto_data(agora)}
    try:
        anteriores = [t for t in _lista(_estado_chaves(DATA / (ARQ_CHAVES + '.bak'))) if isinstance(t, dict)]
        anteriores.append(consulta)
    except (OSError, ValueError):
        anteriores = [consulta] * LIMITE_CONSULTAS
    dados = {'attempts': anteriores, 'blockUntil': ate,
             'aviso': {'ate': ate, 'texto': 'O registro das consultas à SEFAZ estava estragado. Por segurança a fila '
                                            'espera 65 minutos e volta sozinha.'}}
    _gravar_estado(ARQ_CHAVES, dados)
    registrar(f'{ARQ_CHAVES} estava ilegível: recriado com pausa de {JANELA_MINUTOS} minutos.')
    return dados


def _ler_chaves(agora):
    """Estado das consultas por chave ({} se ainda não existe), reparando o arquivo estragado."""
    with _TRAVA_ESTADO:
        try:
            return _estado_chaves(DATA / ARQ_CHAVES)
        except FileNotFoundError:
            return {}
        except OSError as e:     # preso por outro programa: não é estrago, espera
            raise ValueError(f'Não foi possível ler {ARQ_CHAVES}: {e}') from e
        except ValueError:
            try:
                return _reparar_chaves(agora)
            except OSError as e:
                raise ValueError(f'O arquivo {ARQ_CHAVES} está ilegível e não pôde ser recriado: {e}') from e


def _acertar_relogio(chaves, lote, agora):
    """Consulta ou pausa marcada num futuro impossível = o relógio do computador voltou. O registro passa a
    valer como consulta feita AGORA e a pausa é de 65 minutos a partir de agora, nos arquivos que os scripts leem."""
    limite_consulta = agora + TOLERANCIA_RELOGIO
    limite_pausa = agora + timedelta(minutes=JANELA_MINUTOS) + TOLERANCIA_RELOGIO
    lidas = [(t, _data(t.get('at'))) for t in _lista(chaves) if isinstance(t, dict)]
    futuras = [q for _, q in lidas if q and q > limite_consulta]
    for dados, campo in ((chaves, 'blockUntil'), (lote, 'notBefore')):
        d = _data(dados.get(campo))
        if d and d > limite_pausa:
            futuras.append(d - timedelta(minutes=JANELA_MINUTOS))
    if not futuras:
        return chaves, lote
    agora = _segundo_cheio(agora)
    ate = agora + timedelta(minutes=JANELA_MINUTOS)
    texto = (f'O relógio do computador mudou: havia uma consulta registrada em '
             f'{max(futuras).astimezone():%d/%m/%Y às %H:%M}. Confira a data e a hora do Windows. Por segurança a '
             'fila espera 65 minutos e volta sozinha.')
    consultas = [{**t, 'at': _texto_data(agora)} if q and q > limite_consulta else t for t, q in lidas]
    chaves = {**chaves, 'attempts': consultas, 'blockUntil': _texto_data(ate),
              'aviso': {'ate': _texto_data(ate), 'texto': texto}}
    with _TRAVA_ESTADO:
        _gravar_estado(ARQ_CHAVES, chaves)
        d = _data(lote.get('notBefore'))
        if d and d > limite_pausa:
            lote = {**lote, 'notBefore': _texto_data(ate)}
            _gravar_estado(ARQ_LOTE, lote)
    registrar(texto)
    return chaves, lote


def _tentativas_recentes(dados, agora):
    """Consultas dos últimos 65 minutos: lista de (chave, momento)."""
    lista = _lista(dados)
    recentes = []
    for t in lista:
        quando = _data(t.get('at')) if isinstance(t, dict) else None
        if quando and quando > agora - timedelta(minutes=JANELA_MINUTOS):
            recentes.append((str(t.get('key') or '').upper(), quando))
    return sorted(recentes, key=lambda x: x[1])


def estado_limite(agora=None):
    """Situação do limite local, lendo os arquivos de estado dos scripts.

    Devolve {'restantes': n, 'pausa_ate': datetime|None, 'motivo': texto, 'bloqueada': bool,
    'por_chave': {chave: quando a chave pode ser consultada de novo}}. 'bloqueada' = só o usuário resolve
    (o coletor em lote pede revisão); 'pausa_ate' = a fila volta sozinha nessa hora.
    """
    agora = agora or agora_utc()
    r = {'restantes': 0, 'pausa_ate': None, 'motivo': '', 'bloqueada': False, 'por_chave': {}}
    try:
        chaves, lote = _acertar_relogio(_ler_chaves(agora), _ler_estado(ARQ_LOTE), agora)
    except (ValueError, OSError) as e:
        r.update(pausa_ate=agora + timedelta(minutes=ESPERA_FALHA_MINUTOS), motivo=str(e))
        return r
    recentes = _tentativas_recentes(chaves, agora)
    r['restantes'] = max(0, LIMITE_CONSULTAS - len(recentes))
    r['por_chave'] = {k: q + timedelta(minutes=JANELA_MINUTOS) for k, q in recentes}
    pausas = []
    aviso = chaves.get('aviso')     # relógio que mudou ou arquivo recriado; vem primeiro: ganha no empate
    fim = _data(aviso.get('ate')) if isinstance(aviso, dict) else None
    if fim and agora < fim <= agora + timedelta(minutes=JANELA_MINUTOS) + TOLERANCIA_RELOGIO:
        pausas.append((fim, str(aviso.get('texto') or '')))
    bloqueio = _data(chaves.get('blockUntil'))
    if bloqueio and bloqueio > agora:
        pausas.append((bloqueio, 'A SEFAZ respondeu "consumo indevido" (erro 656) e mandou esperar 65 minutos. '
                                 'A fila volta sozinha.'))
    nao_antes = _data(lote.get('notBefore'))
    if nao_antes and nao_antes > agora:
        pausas.append((nao_antes, 'O coletor em lote fez uma consulta há pouco. A fila volta sozinha.'))
    if len(recentes) >= LIMITE_CONSULTAS:
        pausas.append((recentes[len(recentes) - LIMITE_CONSULTAS][1] + timedelta(minutes=JANELA_MINUTOS),
                       'Limite de 10 consultas a cada 65 minutos. A fila volta sozinha.'))
    if pausas:
        r['pausa_ate'], r['motivo'] = max(pausas, key=lambda p: p[0])
    if lote.get('review') is True:
        r.update(bloqueada=True, motivo='O coletor em lote pede revisão. Resolva com o RMS antes de consultar.')
    return r


def _estender_bloqueio(ate):
    """Garante a pausa no arquivo compartilhado (só aumenta, nunca diminui) depois do erro 656."""
    dados = _ler_chaves(ate - timedelta(minutes=JANELA_MINUTOS))
    atual = _data(dados.get('blockUntil'))
    if atual and atual >= ate:
        return
    dados['blockUntil'] = ate.isoformat(timespec='seconds')
    dados.setdefault('attempts', [])
    _gravar_estado(ARQ_CHAVES, dados)


# ---------------------------------------------------------------- preferências
def _pref_int(c, chave, padrao, minimo, maximo):
    try:
        valor = int(ler_preferencia(c, chave, str(padrao)))
    except ValueError:
        return padrao
    return valor if minimo <= valor <= maximo else padrao


def combinado_rms(c):
    """True se o usuário marcou que as consultas foram combinadas com o contador/RMS."""
    return ler_preferencia(c, 'sefaz_combinado_rms', '0') == '1'


# ---------------------------------------------------------------- ler chaves de um texto
def _candidatos(linha):
    """Trechos de 44 caracteres de uma linha, juntando grupos separados por espaço, ponto ou traço."""
    pedacos = re.findall(r'[0-9A-Za-z]+', linha)
    achados, i = [], 0
    while i < len(pedacos):
        tok = pedacos[i]
        if tok.upper().startswith('NFE') and len(tok) >= 47:
            tok = tok[3:]
        if len(tok) >= 44:      # leitor de código de barras, inclusive várias chaves coladas
            pedaco = [tok[n:n + 44] for n in range(0, len(tok), 44)] if len(tok) % 44 == 0 else [tok]
            achados += [p for p in pedaco if sum(ch.isdigit() for ch in p) >= 30]
            i += 1
            continue
        if not tok[0].isdigit():     # a chave começa com o código da UF (dígitos)
            i += 1
            continue
        junto, j = tok, i + 1
        while len(junto) < 44 and j < len(pedacos):
            junto += pedacos[j]
            j += 1
        if len(junto) == 44 and sum(ch.isdigit() for ch in junto) >= 30:
            achados.append(junto)
            i = j
        else:
            i += 1
    return achados


def extrair_chaves(texto):
    """Separa as chaves de um texto (leitor de código de barras ou uma por linha).

    Aceita espaços, pontos e traços dentro da chave e texto ao redor. Devolve (chaves_validas_em_ordem,
    invalidas) onde invalidas são trechos que parecem chave mas não conferem (tamanho, modelo ou dígito).
    """
    if not isinstance(texto, str):
        raise ValueError('Cole as chaves de acesso em texto, uma por linha.')
    if len(texto) > MAX_TEXTO:
        raise ValueError('Texto grande demais. Envie menos chaves de cada vez.')
    validas, invalidas = [], []
    for linha in texto.splitlines():
        achou = False
        for cand in _candidatos(linha):
            achou = True
            try:
                validas.append(chave_nfe(cand))
            except ValueError:
                invalidas.append(cand)
        if not achou and len(re.findall(r'[0-9]', linha)) >= 20:
            invalidas.append(linha.strip()[:80])
    if len(validas) + len(invalidas) > MAX_CHAVES:
        raise ValueError(f'No máximo {MAX_CHAVES} chaves de cada vez.')
    return validas, invalidas


# ---------------------------------------------------------------- adicionar, remover, estado
def adicionar(c, texto, agora=None):
    """Põe chaves na fila. Chave já lançada não gasta consulta; repetida é ignorada. Não faz commit."""
    agora = agora or agora_utc()
    validas, invalidas = extrair_chaves(texto)
    res = {'adicionadas': 0, 'ja_lancadas': 0, 'repetidas': 0, 'invalidas': invalidas}
    quando = _texto_data(agora)
    for chave in validas:
        if c.execute('SELECT 1 FROM fila_sefaz WHERE chave=?', (chave,)).fetchone():
            res['repetidas'] += 1
            continue
        compra = c.execute('SELECT id FROM purchases WHERE ref=?', (chave,)).fetchone()
        if compra:
            c.execute("INSERT INTO fila_sefaz(chave, adicionada, situacao, mensagem, compra_id, atualizada)"
                      " VALUES(?,?,'ja_existia','Esta nota já está lançada. Nenhuma consulta foi gasta.',?,?)",
                      (chave, quando, compra[0], quando))
            res['ja_lancadas'] += 1
        else:
            c.execute("INSERT INTO fila_sefaz(chave, adicionada, situacao, atualizada) VALUES(?,?,'na_fila',?)",
                      (chave, quando, quando))
            res['adicionadas'] += 1
    return res


def remover(c, chave):
    """Tira uma chave da fila (não apaga a compra, se já foi lançada). Não faz commit."""
    chave = chave_nfe(chave)
    linha = c.execute('SELECT situacao FROM fila_sefaz WHERE chave=?', (chave,)).fetchone()
    if not linha:
        raise ValueError('Esta chave não está na fila.')
    if linha['situacao'] == 'consultando':
        raise ValueError('A consulta desta chave está em andamento. Aguarde terminar.')
    c.execute('DELETE FROM fila_sefaz WHERE chave=?', (chave,))


def limpar_lancadas(c):
    """Tira da lista só as notas já lançadas ou que já existiam (as compras continuam). Não faz commit."""
    return c.execute("DELETE FROM fila_sefaz WHERE situacao IN ('lancada','ja_existia')").rowcount


def tentar_agora(c, chave, agora=None):
    """Pede nova tentativa de uma chave. Continua valendo o limite: a consulta só sai quando for permitido."""
    chave = chave_nfe(chave)
    linha = c.execute('SELECT situacao FROM fila_sefaz WHERE chave=?', (chave,)).fetchone()
    if not linha:
        raise ValueError('Esta chave não está na fila.')
    if linha['situacao'] not in ('na_fila', 'resumo', 'erro'):
        raise ValueError('Esta chave não precisa de nova consulta.')
    zerar = ', tentativas=0' if linha['situacao'] == 'erro' else ''
    c.execute(f"UPDATE fila_sefaz SET situacao='na_fila', proxima_tentativa='', atualizada=?{zerar} WHERE chave=?",
              (_texto_data(agora or agora_utc()), chave))


def estado(c, agora=None):
    """A fila inteira no formato da tela: itens, pausa, consultas restantes e se há combinado com o RMS."""
    agora = agora or agora_utc()
    lim = estado_limite(agora)
    rms = combinado_rms(c)
    itens = [{'chave': r['chave'], 'situacao': r['situacao'], 'tentativas': r['tentativas'],
              'proxima_tentativa': r['proxima_tentativa'] or None, 'mensagem': r['mensagem'],
              'compra_id': r['compra_id'], 'adicionada': r['adicionada'],
              'fornecedor': r['fornecedor'], 'dia': r['dia'], 'total': r['total']}
             for r in c.execute('SELECT f.*, s.name fornecedor, p.day dia, p.total total FROM fila_sefaz f '
                                'LEFT JOIN purchases p ON p.id=f.compra_id LEFT JOIN suppliers s ON s.id=p.supplier_id '
                                'ORDER BY f.adicionada DESC, f.rowid DESC')]   # as mais recentes primeiro
    motivo = lim['motivo']
    if not rms:
        motivo = SEM_RMS
    return {'itens': itens, 'pausada_ate': _texto_data(lim['pausa_ate']) if lim['pausa_ate'] else None,
            'motivo_pausa': motivo, 'consultas_restantes': lim['restantes'], 'combinado_rms': rms}


def pendentes(c):
    """Quantas chaves ainda esperam consulta (na fila ou só com resumo)."""
    return c.execute("SELECT COUNT(*) FROM fila_sefaz WHERE situacao IN ('na_fila','resumo')").fetchone()[0]


def limite_esgotado(agora=None):
    """True se agora não pode consultar (limite, pausa ou revisão). Serve para a tela Lançar mandar para a fila."""
    lim = estado_limite(agora)
    return lim['bloqueada'] or lim['pausa_ate'] is not None or lim['restantes'] <= 0


def retomar(c, mensagem='Retomada ao abrir o programa.'):
    """Consulta que ficou 'consultando' (programa fechado ou erro no meio) volta para a fila."""
    return c.execute("UPDATE fila_sefaz SET situacao='na_fila', mensagem=? WHERE situacao='consultando'",
                     (mensagem,)).rowcount


# ---------------------------------------------------------------- processamento (uma consulta por vez)
def escolher(c, agora=None):
    """Escolhe a próxima chave que pode ser consultada AGORA e a marca como 'consultando'.

    Devolve None se nada pode sair: sem combinado com o RMS, limite ou pausa, revisão do coletor ou
    nenhuma chave no horário. Não faz commit.
    """
    agora = agora or agora_utc()
    if not combinado_rms(c):
        return None
    lim = estado_limite(agora)
    if lim['bloqueada'] or lim['pausa_ate'] or lim['restantes'] <= 0:
        return None
    for r in c.execute("SELECT chave, proxima_tentativa FROM fila_sefaz WHERE situacao IN ('na_fila','resumo')"
                       " ORDER BY adicionada, rowid"):
        quando = _data(r['proxima_tentativa'])
        liberada = lim['por_chave'].get(r['chave'])
        esperando = quando and agora < quando <= agora + MAIOR_ESPERA_LINHA    # além disso o relógio mudou
        if esperando or (liberada and liberada > agora):
            continue
        c.execute("UPDATE fila_sefaz SET situacao='consultando', atualizada=? WHERE chave=?",
                  (_texto_data(agora), r['chave']))
        return r['chave']
    return None


def _marcar(c, chave, situacao, mensagem, agora, proxima='', compra_id=None, tentativas=None):
    extra, valores = '', []
    if tentativas is not None:
        extra, valores = ', tentativas=?', [tentativas]
    c.execute(f'UPDATE fila_sefaz SET situacao=?, mensagem=?, proxima_tentativa=?, compra_id=?, atualizada=?{extra}'
              ' WHERE chave=?', (situacao, mensagem[:600], proxima, compra_id, _texto_data(agora), *valores, chave))


def _falha_temporaria(c, chave, erro, agora):
    """Rede ou script falhou: tenta de novo mais tarde, SEM contar tentativa."""
    lim = estado_limite(agora)
    espera = agora + timedelta(minutes=ESPERA_FALHA_MINUTOS)
    espera = max(espera, lim['por_chave'].get(chave, espera))
    _marcar(c, chave, 'na_fila', f'Não foi possível consultar agora ({str(erro)[:300]}). Tento de novo sozinho.',
            agora, _texto_data(espera))


def _compra_da_chave(c, chave):
    r = c.execute('SELECT id FROM purchases WHERE ref=?', (chave,)).fetchone()
    if r:
        return r[0]
    r = c.execute('SELECT compra_id FROM documents WHERE ref=? AND compra_id IS NOT NULL ORDER BY rowid DESC',
                  (chave,)).fetchone()
    return r[0] if r else None


def _so_resumo(c, chave, agora):
    """A SEFAZ só entregou o resumo: tenta de novo depois, até o limite de tentativas."""
    feitas = c.execute('SELECT tentativas FROM fila_sefaz WHERE chave=?', (chave,)).fetchone()[0] + 1
    maximo = _pref_int(c, 'fila_resumo_tentativas', 3, 1, 5)
    horas = _pref_int(c, 'fila_resumo_intervalo_horas', 24, 6, 72)
    if feitas >= maximo:
        _marcar(c, chave, 'erro', f'A SEFAZ só entregou o resumo da nota depois de {feitas} tentativa(s). '
                'Lance pelo XML ou pela chave quando a nota completa estiver disponível.', agora, tentativas=feitas)
    else:
        _marcar(c, chave, 'resumo', f'Só o resumo da nota está disponível (tentativa {feitas} de {maximo}). '
                f'Nova consulta em {horas} horas.', agora, _texto_data(agora + timedelta(hours=horas)),
                tentativas=feitas)


def _tratar_resposta(c, chave, bruto, agora):
    """Interpreta a resposta da SEFAZ e atualiza a linha da fila. Não faz commit."""
    ret = ler_xml(bruto).find('.//retDistDFeInt')
    if ret is None:
        raise ValueError('Resposta da SEFAZ em formato inesperado')
    status, motivo = _t(ret, 'cStat'), _t(ret, 'xMotivo')
    if status == '656':
        ate = agora + timedelta(minutes=JANELA_MINUTOS)
        _estender_bloqueio(ate)
        _marcar(c, chave, 'na_fila', 'A SEFAZ avisou consumo indevido (656). A fila inteira ficou em pausa e '
                'esta chave será consultada depois.', agora, _texto_data(ate))
        return
    if status != '138':
        texto = 'A SEFAZ não encontrou documentos para esta chave.' if status == '137' else \
            f'A SEFAZ respondeu {status}: {motivo}'
        _marcar(c, chave, 'erro', texto, agora)
        return
    c.execute('SAVEPOINT fila_importar')
    try:
        r = importar_resposta(c, chave, bruto)
    except (ValueError, KeyError) as e:
        c.execute('ROLLBACK TO fila_importar')
        c.execute('RELEASE fila_importar')
        _marcar(c, chave, 'erro', f'A resposta não pôde ser importada: {e}', agora)
        return
    except BaseException:       # zip/gzip estragado etc.: desfaz o que entrou pela metade
        c.execute('ROLLBACK TO fila_importar')
        c.execute('RELEASE fila_importar')
        raise
    c.execute('RELEASE fila_importar')
    compra = _compra_da_chave(c, chave)
    tipos = set(r['results'])
    if r['purchase']:
        _marcar(c, chave, 'lancada', 'Nota lançada.', agora, compra_id=r['purchase']['id'])
    elif tipos and tipos <= {'resumo', 'duplicado'}:
        _so_resumo(c, chave, agora)
    elif 'cancelamento' in tipos:
        _marcar(c, chave, 'erro', 'A nota consta como cancelada na SEFAZ. Nada foi lançado.', agora)
    elif tipos:
        _marcar(c, chave, 'lancada', 'Nota recebida. Confira em Notas: ' + ', '.join(sorted(tipos)) + '.', agora,
                compra_id=compra)
    else:
        _marcar(c, chave, 'erro', 'A SEFAZ não entregou documentos para esta chave.', agora)


def concluir(c, chave, agora=None, bruto=None, erro=None):
    """Registra o resultado de uma consulta (resposta em bytes ou o erro). Não faz commit."""
    agora = agora or agora_utc()
    if isinstance(erro, (ValueError, OSError)):
        _falha_temporaria(c, chave, erro, agora)
        return
    try:
        if erro is not None:
            raise erro
        _tratar_resposta(c, chave, bruto, agora)
    except ValueError as e:
        _marcar(c, chave, 'erro', str(e), agora)
    except Exception as e:  # pylint: disable=broad-exception-caught
        registrar(f'Resposta da SEFAZ ilegível (chave {chave})', e)
        _marcar(c, chave, 'erro', RESPOSTA_ESTRAGADA, agora)


def _consulta_padrao(chave):
    return sefaz.consultar_sefaz(chave)


def rodar_uma(c, agora=None, consultar=None):
    """Uma volta completa na conexão c (usada nos testes). Devolve a chave consultada ou None."""
    chave = escolher(c, agora)
    if not chave:
        return None
    try:
        bruto = (consultar or _consulta_padrao)(chave)
    except Exception as e:  # pylint: disable=broad-exception-caught
        concluir(c, chave, agora, erro=e)
    else:
        concluir(c, chave, agora, bruto=bruto)
    return chave


def passo(agora=None, consultar=None):
    """Uma volta da thread: escolhe, consulta SEM segurar o banco e grava. Devolve True se consultou."""
    with _TRAVA_PASSO:
        relogio = agora or agora_utc
        with transacao() as c:
            # com a trava na mão não há consulta em andamento: o que está 'consultando' ficou órfão
            retomar(c, 'A consulta anterior não terminou. Vai ser feita de novo.')
            chave = escolher(c, relogio())
        if not chave:
            return False
        try:
            bruto, erro = (consultar or _consulta_padrao)(chave), None
        except Exception as e:  # pylint: disable=broad-exception-caught
            bruto, erro = None, e
        try:
            with transacao() as c:
                concluir(c, chave, relogio(), bruto=bruto, erro=erro)
        except Exception as e:  # pylint: disable=broad-exception-caught
            registrar(f'Não foi possível gravar o resultado da consulta (chave {chave})', e)
            with transacao() as c:
                _marcar(c, chave, 'erro', RESPOSTA_ESTRAGADA, relogio())
        backup.avisar_mudanca()   # a fila grava fora do servidor: dispara o backup após mudança
        return True


# ---------------------------------------------------------------- thread
def _laco(intervalo):
    ultimo = ''
    while not _PARAR.is_set():
        fez = False
        try:
            fez = passo()
            ultimo = ''
        except Exception as e:  # pylint: disable=broad-exception-caught
            # a fila nunca derruba o programa; o mesmo erro repetido não enche o log
            if f'{type(e).__name__}: {e}' != ultimo:
                ultimo = f'{type(e).__name__}: {e}'
                registrar('A fila da SEFAZ falhou; tenta de novo sozinha', e)
        _ACORDAR.wait(1 if fez else intervalo)
        _ACORDAR.clear()


def acordar():
    """Avisa a thread que há chave nova ou pedido de nova tentativa."""
    _ACORDAR.set()


def iniciar(intervalo=30):
    """Liga a fila: retoma o que ficou pela metade e inicia a thread (uma só). Chame ao abrir o programa."""
    if _THREAD and _THREAD[0].is_alive():
        return _THREAD[0]
    with transacao() as c:
        retomar(c)
    _PARAR.clear()
    t = threading.Thread(target=_laco, args=(intervalo,), name='fila-sefaz', daemon=True)
    _THREAD[:] = [t]
    t.start()
    return t


def parar():
    """Para a thread (usado ao fechar o programa e nos testes)."""
    _PARAR.set()
    _ACORDAR.set()
