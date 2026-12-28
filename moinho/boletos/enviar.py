"""Leva para a planilha do financeiro o que foi feito no programa e depois lê a planilha.

``boletos_envio`` guarda o que falta levar: ``lancar`` (boleto novo), ``gravar`` (pago, desfeito ou corrigido) e
``excluir``; ``ok`` = a planilha já tem. Depois de levado, vale o que estiver na planilha.

Antes de escrever uma linha NOVA, procura uma pendente sem dono com o mesmo valor e vencimento perto: pode ser a
mesma conta com outro nome. Nesse caso não grava e avisa (``boletos_repetidos``); a pessoa pode mandar gravar assim.

Cuidados: o arquivo só é gravado se ninguém o estiver usando neste computador e se ele não mudou desde a
leitura; antes, vai uma cópia para ``dados/planilha-boletos``. Enquanto não der, o pedido fica esperando e o
programa tenta de novo a cada minuto.
"""
import ctypes
from datetime import date, datetime
import io
import json
import os
from pathlib import Path
import re
import threading
import time
import traceback
import zipfile

from moinho.boletos import escrever, importar as imp, planilha
from moinho.nucleo import config
from moinho.nucleo.banco import gravar_preferencia, inicio_mes, ler_preferencia, planilha_em_espera, transacao
from moinho.nucleo.registro import registrar

COPIAS = 30
MARCA_GRAVANDO = 'gravando.json'     # existe só enquanto a planilha está sendo escrita
REPETIDOS = 'boletos_repetidos'     # {id: {'texto', 'forcar'}} das linhas novas que ficaram sem gravar
_acordar, _parar = threading.Event(), threading.Event()
_gravando = threading.Lock()         # uma escrita no arquivo de cada vez; fechar o programa espera
TRAVA_LACO = threading.Lock()        # a rotina de fundo segura enquanto leva; restaurar backup também
_THREAD = []


class EmUso(Exception):
    """A planilha está aberta ou mudou neste instante: tentar mais tarde."""


class EmEspera(ValueError):
    """Depois de restaurar um backup, a gravação espera a confirmação da pessoa."""


def ativo(c):
    """Há planilha escolhida e a gravação está ligada?"""
    return bool(ler_preferencia(c, 'boletos_planilha', '')) and ler_preferencia(c, 'boletos_gravar', '1') == '1'


def pedir(c, boleto_id, acao, antes=None):
    """Anota o que levar para a planilha. ``antes`` = os dados como estão lá, quando o boleto é corrigido."""
    if not ativo(c):
        return
    atual = c.execute('SELECT acao, antes FROM boletos_envio WHERE boleto_id=?', (boleto_id,)).fetchone()
    if atual and atual['acao'] == 'lancar' and acao == 'gravar':
        ja_pago = c.execute("SELECT 1 FROM boletos WHERE id=? AND situacao='pago'", (boleto_id,)).fetchone()
        acao = 'gravar' if ja_pago else 'lancar'
    guardado = atual['antes'] if atual and atual['antes'] else json.dumps(antes) if antes else ''
    c.execute('INSERT OR REPLACE INTO boletos_envio(boleto_id, acao, antes) VALUES(?,?,?)', (boleto_id, acao, guardado))


def repetidos(c):
    """{id: {'texto', 'forcar'}} das linhas que não foram gravadas para não repetir na planilha."""
    try:
        return json.loads(ler_preferencia(c, REPETIDOS, '') or '{}')
    except ValueError:
        return {}


def gravar_repetidos(c, d):
    gravar_preferencia(c, REPETIDOS, json.dumps(d, ensure_ascii=False) if d else '')


def esperando(c):
    """Quantos boletos ainda faltam levar."""
    return c.execute("SELECT COUNT(*) FROM boletos_envio WHERE acao<>'ok'").fetchone()[0] if ativo(c) else 0


def fora(c):
    """Boletos que estão só no programa: em aberto ou pagos aqui, sem linha na planilha e sem pedido esperando."""
    if not ativo(c):
        return []
    return c.execute('''SELECT b.id, b.situacao FROM boletos b LEFT JOIN boletos_envio e ON e.boleto_id=b.id
        LEFT JOIN purchases p ON p.id=b.purchase_id WHERE b.origem<>'planilha' AND b.aba=''
        AND COALESCE(e.acao,'ok')='ok' AND (p.id IS NULL OR p.status='active')
        AND (b.situacao='pendente' OR (b.situacao='pago' AND b.pago_por='app')) ORDER BY b.id''').fetchall()


# ---------------------------------------------------------------- arquivo
def _aberta_no_excel(nome):
    """Uma planilha do OneDrive pode estar aberta no Excel sem travar o arquivo: olha também o título das janelas."""
    if os.name != 'nt':
        return False
    achou, usuario = [], ctypes.windll.user32
    tipo = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def ver(janela, _):
        buf = ctypes.create_unicode_buffer(400)
        usuario.GetWindowTextW(ctypes.c_void_p(janela), buf, 400)
        titulo = buf.value.lower()
        if 'excel' in titulo and titulo.startswith(nome.lower()):
            achou.append(1)
        return True
    usuario.EnumWindows(tipo(ver), None)
    return bool(achou)


def _copia(p, bruto):
    pasta = config.DATA / 'planilha-boletos'
    pasta.mkdir(parents=True, exist_ok=True)
    copia = pasta / f'{p.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}{p.suffix}'
    with copia.open('wb') as f:
        f.write(bruto)
        f.flush()
        os.fsync(f.fileno())
    for velho in sorted(pasta.glob('*.xls?'), key=lambda x: x.stat().st_mtime)[:-COPIAS]:
        velho.unlink(missing_ok=True)
    return copia


def _marca():
    return config.DATA / 'planilha-boletos' / MARCA_GRAVANDO


def _anotar_gravacao(p, copia):
    with _marca().open('w', encoding='utf-8') as f:
        json.dump({'planilha': str(p), 'copia': str(copia)}, f)
        f.flush()
        os.fsync(f.fileno())


def _abre(bruto):
    """O conteúdo é um .xlsx inteiro (todas as partes conferem)?"""
    try:
        with zipfile.ZipFile(io.BytesIO(bruto)) as z:
            return z.testzip() is None
    except Exception:  # pylint: disable=broad-exception-caught  # arquivo cortado dá vários tipos de erro
        return False


def _regravar(f, conteudo):
    f.seek(0)
    f.write(conteudo)
    f.truncate()
    f.flush()
    os.fsync(f.fileno())


def recuperar():
    """Gravação cortada no meio (queda de energia): devolve a cópia anterior ao mesmo arquivo.
    Só mexe se a planilha não abre; se não der agora, a marca fica e tenta depois."""
    with _gravando:
        try:
            dados = json.loads(_marca().read_text(encoding='utf-8'))
            p, copia = Path(dados['planilha']), Path(dados['copia'])
        except FileNotFoundError:
            return
        except (ValueError, KeyError, TypeError):
            _marca().unlink(missing_ok=True)     # a marca é que ficou pela metade: a planilha nem foi tocada
            return
        try:
            if p.is_file() and not _abre(p.read_bytes()):
                anterior = copia.read_bytes()
                with open(p, 'r+b') as f:
                    _regravar(f, anterior)
                registrar(f'Gravação cortada: {p} voltou à cópia {copia}.')
        except OSError as e:
            registrar('Não foi possível recuperar a planilha agora', e)
            return
        _marca().unlink(missing_ok=True)


def _trocar(p, bruto, novo):
    """Troca o conteúdo no mesmo arquivo (o compartilhamento do OneDrive continua valendo)."""
    if planilha_em_espera():
        raise EmEspera('a gravação está em espera porque um backup foi restaurado. Confira a planilha e libere '
                       'em Configurações, na parte Backup')
    if _aberta_no_excel(p.stem):
        raise EmUso('A planilha está aberta no Excel.')
    try:
        with _gravando, open(p, 'r+b') as f:
            if f.read() != bruto:
                raise EmUso('A planilha acabou de mudar.')
            _anotar_gravacao(p, _copia(p, bruto))
            try:
                _regravar(f, novo)
            except OSError:
                _regravar(f, bruto)     # se nem isto der, a marca fica e recuperar() resolve
                _marca().unlink(missing_ok=True)
                raise
            _marca().unlink(missing_ok=True)
    except OSError as e:
        raise EmUso('A planilha está aberta ou não aceita gravação.') from e


# ---------------------------------------------------------------- o que muda
def _valor(b, na_planilha):
    """O valor pago vai para a planilha quando o número da nota ainda permite reconhecer a linha na leitura."""
    if b['situacao'] == 'pago' and b['valor_pago'] != b['valor']:
        if len(b['nf']) >= 4 and abs(b['valor_pago'] - b['valor']) * 5 <= b['valor']:
            return escrever.numero(b['valor_pago'] / 100)
    elif na_planilha and not b['antes']:
        atual = re.search(r'<v>([\d.]+)</v>', na_planilha[1])
        if atual and abs(round(float(atual.group(1)) * 100) - b['valor']) * 50 <= b['valor']:
            return na_planilha       # não troca o valor do financeiro (ex.: com a taxa do boleto)
    return escrever.numero(b['valor'] / 100)


def _preencher(linha, b):
    novo = all(v == escrever.VAZIA for v in linha)
    # ``so_valor``: pagamento em parte; o nome que o financeiro usa na linha não muda.
    if novo or b['antes'] and not json.loads(b['antes']).get('so_valor'):
        nf = b['nf']
        linha[0] = escrever.texto(b['empresa'])
        linha[1] = escrever.texto(b['descricao']) if b['descricao'] else linha[1]
        linha[2] = escrever.numero(nf) if nf.isdigit() and nf[0] != '0' and len(nf) <= 15 else escrever.texto(nf)
        linha[4] = escrever.data(date.fromisoformat(b['vencimento'])) if b['vencimento'] else escrever.VAZIA
    linha[3] = _valor(b, None if novo else linha[3])
    pago = b['situacao'] == 'pago'
    linha[5] = escrever.texto(f'PAGO {b["pago_em"][8:]}/{b["pago_em"][5:7]}' if pago else 'PENDENTE')


class _Mudancas:  # pylint: disable=too-many-instance-attributes
    """Aplica os pedidos na planilha em memória."""

    def __init__(self, livro, meses, achados, hoje_mes, soltas, repetidos_):
        self.livro, self.meses, self.achados, self.hoje_mes = livro, meses, achados, hoje_mes
        self.soltas, self.repetidos = soltas, repetidos_
        self.mudou, self.avisos = False, []

    def _aba_do_mes(self, mes):
        """A aba do mês da empresa; o que é de antes da primeira aba vai para a primeira."""
        por_mes = {m: n for n, m in self.meses.items()}
        if mes in por_mes:
            return por_mes[mes]
        primeira = min(por_mes, default='')
        return por_mes[primeira] if mes < primeira else None

    def _sem_aba(self, b, mes):
        self.avisos.append(f'{b["empresa"]}: a planilha não tem a aba de {mes[5:]}/{mes[:4]}; ficou só no programa.')

    def aplicar(self, b):
        """Faz o pedido de um boleto."""
        r = self.achados.get(b['id'])
        if b['acao'] == 'lancar':
            if r or b['situacao'] != 'pendente' or b['nota_status'] not in (None, 'active'):
                return
            self._nova(self._aba_do_mes(self.hoje_mes), b, self.hoje_mes)
            return
        origem = self.livro.aba(r['aba']) if r else None
        if b['acao'] == 'excluir':
            if r:
                origem.tirar(r['tabela'], r['objeto'])
                self.mudou = True
            return
        pago = b['situacao'] == 'pago'
        if not r:
            mes = b['mes'] if pago else self.hoje_mes
            self._nova(self._aba_do_mes(mes), b, mes)
            return
        nome = next((n for n, m in self.meses.items() if pago and m == b['mes']), r['aba'])
        destino = self.livro.aba(nome)
        origem.tirar(r['tabela'], r['objeto'])
        _preencher(r['objeto'], b)
        destino.por(int(pago), r['objeto'])
        self.mudou = True

    def _ja_parece_estar(self, b):
        """Há uma pendente sem dono que pode ser esta conta? Então não grava outra."""
        antes = self.repetidos.pop(str(b['id']), None)
        if (antes and antes['forcar']) or not b['vencimento']:
            return False
        venc = date.fromisoformat(b['vencimento'])
        igual = next((r for r in self.soltas if r['valor'] == b['valor'] and r['vencimento']
                      and abs((r['vencimento'] - venc).days) <= imp.DIAS_PERTO
                      and not imp._contradiz(r['nf'], b['nf'])), None)  # pylint: disable=protected-access
        if not igual:
            return False
        self.soltas.remove(igual)       # cada linha segura uma conta só
        valor = f'{b["valor"] / 100:.2f}'.replace('.', ',')
        texto = (f'{b["empresa"]}, R$ {valor}, vence {venc:%d/%m}: não gravei linha nova porque a aba '
                 f'{igual["aba"]}, linha {igual["linha"]}, já tem uma pendente de "{igual["empresa"]}" com o mesmo valor. '
                 'Se for a mesma conta, acerte o nome ou o número da nota lá; se for outra, grave mesmo assim.')
        self.repetidos[str(b['id'])] = {'texto': texto, 'forcar': False}
        self.avisos.append(texto)
        return True

    def _nova(self, nome, b, mes):
        if not nome:
            self._sem_aba(b, mes)
            return
        if self._ja_parece_estar(b):
            return
        linha = [escrever.VAZIA] * 6
        _preencher(linha, b)
        self.livro.aba(nome).por(int(b['situacao'] == 'pago'), linha)
        self.mudou = True


def _pedidos(c):
    return [dict(r) for r in c.execute('''SELECT b.*, e.acao, e.antes, p.status nota_status FROM boletos_envio e
        JOIN boletos b ON b.id=e.boleto_id LEFT JOIN purchases p ON p.id=b.purchase_id
        WHERE e.acao<>'ok' ORDER BY b.vencimento, b.id''')]


def _gravar(c, caminho, hoje):
    """Leva os pedidos. Devolve (quantos, avisos)."""
    pedidos, comeco = _pedidos(c), inicio_mes(c)
    if not pedidos:
        return 0, []
    p = Path(caminho)
    try:
        bruto = p.read_bytes()
        livro = escrever.Livro(bruto)
    except OSError as e:
        raise EmUso('A planilha está aberta ou não foi encontrada.') from e
    lida = planilha.interpretar(livro.valores, p.stem, comeco, hoje)
    casados = imp.casar(lida['boletos'], imp.para_casar(c))
    achados = {b['id']: lida['boletos'][i] for i, b in casados.items()}
    soltas = [r for i, r in enumerate(lida['boletos']) if i not in casados and not r['pago']]
    meses = planilha.meses_das_abas(livro.valores, p.stem)
    if not meses:
        raise escrever.ForaDoModelo('não deu para saber o ano das abas; coloque o ano no nome do arquivo')
    for b in pedidos:
        r = achados.get(b['id'])
        if r:
            r['objeto'] = livro.aba(r['aba']).linha(r['tabela'], r['linha'])
    m = _Mudancas(livro, meses, achados, planilha.mes_do_dia(hoje, comeco), soltas, repetidos(c))
    for b in pedidos:
        m.aplicar(b)
    if m.mudou:
        novo = livro.gerar()
        _trocar(p, bruto, novo)
    gravar_repetidos(c, m.repetidos)
    for b in pedidos:
        if b['acao'] == 'excluir':
            c.execute('DELETE FROM boletos_envio WHERE boleto_id=?', (b['id'],))
            c.execute("DELETE FROM boletos WHERE id=? AND origem='manual' AND situacao='cancelado'", (b['id'],))
        else:
            c.execute("UPDATE boletos_envio SET acao='ok', antes='' WHERE boleto_id=?", (b['id'],))
    return len(pedidos) - len(m.avisos), m.avisos


def sincronizar(c, hoje=None):
    """Grava o que falta e lê a planilha. Se ela estiver em uso, o que falta fica esperando."""
    hoje, caminho = hoje or date.today(), ler_preferencia(c, 'boletos_planilha', '')
    gravados, avisos, motivo = 0, [], ''
    if not c.in_transaction:
        c.execute('BEGIN IMMEDIATE')     # a tela e a rotina de fundo não gravam ao mesmo tempo
    if ativo(c):
        try:
            gravados, avisos = _gravar(c, caminho, hoje)
        except EmUso as e:
            motivo = f'{e} Feche a planilha: o programa tenta de novo sozinho.'
        except ValueError as e:         # fora do modelo ou arquivo ilegível: nada foi gravado
            motivo = f'O programa não gravou nesta planilha: {e}.'
    gravar_preferencia(c, 'boletos_motivo', motivo)
    try:
        r = imp.importar(c, caminho, inicio_mes(c), hoje)
    except ValueError:
        if not motivo:
            raise
        r = imp.leitura(c, caminho)
    return {**r, 'gravados': gravados, 'avisos_gravacao': avisos, 'motivo': motivo, 'esperando': esperando(c)}


# ---------------------------------------------------------------- em segundo plano
def acordar():
    """Algo mudou no programa: levar logo, sem esperar o próximo minuto."""
    _acordar.set()


def parar(espera=30):
    """Encerra a rotina de fundo, esperando a gravação na planilha terminar (no máximo ``espera`` segundos)."""
    _parar.set()
    _acordar.set()
    fim = time.monotonic() + espera
    if _THREAD and _THREAD[0].is_alive():
        _THREAD[0].join(espera)
    if _gravando.acquire(timeout=max(0.0, fim - time.monotonic())):  # pylint: disable=consider-using-with
        _gravando.release()     # também a gravação pedida pela tela
    else:
        registrar('Fechando sem esperar mais a gravação na planilha.')


def _avisar_ilegivel():
    """Se a planilha não abre mais, o motivo na tela aponta a última cópia feita pelo programa."""
    with transacao() as c:
        caminho = ler_preferencia(c, 'boletos_planilha', '')
        copias = sorted((config.DATA / 'planilha-boletos').glob('*.xls?'), key=lambda x: x.stat().st_mtime)
        if not caminho or not copias:
            return
        try:
            bruto = Path(caminho).read_bytes()
        except OSError:
            return              # presa ou sumida: o motivo de sempre já explica
        if not _abre(bruto):
            gravar_preferencia(c, 'boletos_motivo', 'A planilha não abre (arquivo estragado). A última cópia feita '
                               f'pelo programa está em {copias[-1]}.')


def _laco(intervalo):
    try:
        recuperar()
    except Exception as e:  # pylint: disable=broad-exception-caught
        registrar('Falha ao recuperar a planilha', e)
    while not _parar.is_set():
        _acordar.wait(intervalo)
        _acordar.clear()
        if _parar.wait(1.5):            # junta mudanças seguidas
            return
        try:
            with TRAVA_LACO:
                recuperar()
                faltam = False
                try:
                    with transacao() as c:
                        faltam = bool(esperando(c))
                        if faltam:
                            sincronizar(c)
                except ValueError:
                    pass                # planilha sumiu ou está ilegível: a tela Boletos mostra o motivo
                if faltam:
                    _avisar_ilegivel()
        except Exception:  # pylint: disable=broad-exception-caught
            traceback.print_exc()


def iniciar(intervalo=60):
    """Rotina que leva os boletos para a planilha enquanto o programa está aberto."""
    _parar.clear()
    t = threading.Thread(target=_laco, args=(intervalo,), name='planilha-boletos', daemon=True)
    _THREAD[:] = [t]
    t.start()
