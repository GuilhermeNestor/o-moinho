"""Fechamento de caixa do Gourmet: .xls, impressão capturada, conferências, gravação e ajudante de impressão.
Só dados fictícios, criados aqui."""
# pylint: disable=missing-function-docstring,redefined-outer-name
from datetime import date
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

import pytest

from moinho.nucleo import banco
from moinho.telas import lucro, vendas as tela
from moinho.vendas import fechamento as leitor, fechamentos, impressora, xls

RAIZ = Path(__file__).resolve().parents[2]
RISCO = '-' * 40


def br(centavos):
    return f'{centavos / 100:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def relatorio(numero=10, dia='20/12/2026', horas=('10:40', '14:50:11'), produtos=None, dinheiro=30000, cartoes=None, **k):
    """Papel de 40 colunas do Gourmet, com as somas certas (a não ser que o teste peça outra coisa)."""
    produtos = produtos or [('333', '.BUFFET FIN', '10,000', 80000), ('3953', 'MEIO BUFFET', '2,000', 10000),
                            ('334', '.RODIZIO FI', '3,000', 30000), ('126', 'MARMITA MEDI', '1,000', 2700),
                            ('2816', 'BUFFET KILO', '0,130', 1300), ('7', 'ÁGUA COM GÁ 5', '2,000', 1000)]
    cartoes = cartoes if cartoes is not None else [('CARTAO CRÉDITO A VISTA', 60000), ('CARTAO DÉBITO', 25000), ('PIX DÉBITO', 10000)]
    soma, tef = sum(p[3] for p in produtos), sum(v for _, v in cartoes)
    cartao, suprimento, prazo = k.get('cartao', tef), k.get('suprimento', 0), k.get('prazo', 0)
    return '\n'.join([
        'Empresa de Teste Ltda', 'Demonstrativo de Fechamento de Caixa', '=' * 40, 'Usuário...: caixa1 - Caixa1',
        f'Caixa Nro.: {numero}', f'Abertura..: {dia} {horas[0]}', f'Fechamento: {dia + " " + horas[1] if horas[1] else ""}', '=' * 40,
        'PRODUTOS VENDIDOS ( + )', RISCO, 'Código Descrição   Quantidade   R$ Total', RISCO,
        *[f'{c:<5}{n:<13}{q:>9} {br(t):>11}' for c, n, q, t in produtos], RISCO, f'TOTAL DE PRODUTOS(=): {br(k.get("total_produtos", soma))}',
        '=' * 40, 'MOVIMENTOS', RISCO, 'Histórico     Entrada(+)     Saída (-)', RISCO, f'V  Venda   {br(soma)}', RISCO,
        'Saldo Inicial(=): 0,00', 'Movimentações:', f'      Dinheiro(+): {br(dinheiro + suprimento)}', f'      Cartão(+): {br(cartao)}',
        '      Cheque(+): 0,00', '      Vale(+): 0,00', '      Banco(+): 0,00', f'Total Entradas(=): {br(soma + suprimento)}',
        'Disponível:', '      Dinheiro(=): 999,00', '      Cartão(=): 999,00', 'Total Saídas(=): 0,00',
        'Diferença(=): -1,50', 'Total de Descontos(=): 7,00', 'Ticket Médio(=): 62,50', '=' * 40,
        'RESUMO CAIXA / VENDAS', RISCO, f'Total Vendas: {br(soma)}', f'Vendas A Vista: {br(soma - prazo)}', f'Vendas A Prazo: {br(prazo)}',
        '=' * 40, 'DEMONSTRATIVO DE CARTÕES TEF', RISCO, 'Rede   Operação   R$ Total', RISCO,
        *[f'{n:<28}{br(v):>12}' for n, v in cartoes], RISCO, f'TOTAL DE TEF(=): {br(tef)}', '=' * 40,
        'DEMONSTRATIVO DE ESTORNOS', '*cancelamentos no atendimento ao cliente', RISCO, 'Docto Cliente Produto Qtde R$ Total', RISCO,
        '24711 Consumido PÃO COM  1,00 13,00', 'errado', '37376  .RODIZI 3,00 314,70', 'ERR', RISCO, 'TOTAL DE ESTORNOS(=): 327,70', '=' * 40, ''])


def bobina(texto, tabela='cp850'):
    """O mesmo papel com os comandos de uma impressora térmica."""
    b = b'\x1b@\x1bt\x02\x1ba\x01' + b'\x1dv0\x00\x02\x00\x03\x00' + b'\n\x1bA@!!'     # logotipo com bytes que parecem comandos
    for linha in texto.encode(tabela).split(b'\n'):
        b += b'\x1bE\x01' + linha + b'\x1bE\x00\r\n' if b'TOTAL' in linha else linha + b'\r\n'
    return b + b'\x1bd\x05\x1dVB\x00'


def test_impressao_capturada_em_varias_tabelas_de_acentos():
    for tabela in ('cp850', 'cp860', 'cp1252', 'utf-8'):
        texto, imagem = impressora.texto(bobina(relatorio(), tabela))
        assert imagem
        assert [x.strip() for x in texto.split('\n') if x.strip()] == [x.strip() for x in relatorio().split('\n') if x.strip()], tabela


def test_comandos_cortados_no_fim_nao_quebram():
    inteiro = bobina(relatorio())
    for n in range(0, len(inteiro), 7):
        impressora.texto(inteiro[:n])
    for lixo in (b'\x1b', b'\x1d(', b'\x1dv0', b'\x1b*', b'\x1dk', b'\x10\x04', b'\x1b$\x01'):
        impressora.texto(lixo)
    assert impressora.texto(b'Caixa\x1b$\x10\x00Nro')[0] == 'Caixa Nro'


def test_le_o_relatorio_inteiro():
    r = leitor.interpretar(leitor.linhas_do_arquivo(bobina(relatorio())))
    assert (r['numero'], r['dia'], r['turno'], r['total']) == (10, '2026-12-20', 'almoco', 125000)
    assert [r[f] for f in fechamentos.FORMAS] == [30000, 25000, 60000, 10000]
    assert (r['diferenca'], r['descontos'], r['ticket'], r['estornado']) == (-150, 700, 6250, 32770)
    assert r['pessoas'] == {'buffet': 12, 'rodizio': 3, 'chuleta': 0, 'marmita': 1, 'meias': 2}       # por quilo não conta
    assert r['itens'][5] == {'codigo': '7', 'nome': 'ÁGUA COM GÁ 5', 'qtd': '2.000', 'total': 1000}
    assert [(e['docto'], e['produto'], e['motivo']) for e in r['estornos']] == [('24711', 'PÃO COM', 'errado'), ('37376', 'RODIZI', 'ERR')]
    assert not r['avisos']


def test_turno_pelo_horario():
    casos = {('06:00', '10:30'): 'cafe', ('10:41', '14:51'): 'almoco', ('14:51', '18:10'): 'tarde', ('18:10', '22:30'): 'janta'}
    for horas, turno in casos.items():
        assert leitor.interpretar(relatorio(horas=horas).split('\n'))['turno'] == turno


@pytest.mark.parametrize('extra, trecho, formas', [
    ({'total_produtos': 125100}, 'soma dos produtos', [30000, 25000, 60000, 10000]),
    ({'suprimento': 20000}, 'não são venda', [30000, 25000, 60000, 10000]),
    ({'prazo': 5000, 'dinheiro': 25000}, 'a prazo', [25000, 25000, 60000, 10000]),
    ({'cartao': 95000, 'cartoes': [('CARTAO DÉBITO', 25000), ('PIX DÉBITO', 10000)]}, 'contados como crédito', [30000, 25000, 60000, 10000]),
    ({'dinheiro': 20000}, 'formas de pagamento somam', [20000, 25000, 60000, 10000]),
])
def test_diferencas_viram_aviso(extra, trecho, formas):
    r = leitor.interpretar(relatorio(**extra).split('\n'))
    assert any(trecho in a for a in r['avisos']), r['avisos']
    assert [r[f] for f in fechamentos.FORMAS] == formas


def test_recusa_o_que_nao_da_para_lancar():
    with pytest.raises(leitor.NaoEFechamento):
        leitor.interpretar(['Pedido da cozinha', '2 x salada'])
    with pytest.raises(leitor.FechamentoInvalido, match='ainda estava aberto'):
        leitor.interpretar(relatorio(horas=('10:40', '')).split('\n'))
    with pytest.raises(leitor.FechamentoInvalido, match='incompleto'):
        leitor.interpretar(relatorio().split('\n')[:20])
    with pytest.raises(leitor.FechamentoInvalido, match='desenho'):
        leitor.linhas_do_arquivo(b'\x1dv0\x00\x01\x00\x02\x00ab\x1dVB\x00')
    with pytest.raises(leitor.NaoEFechamento, match='XLS'):
        leitor.linhas_do_arquivo(b'%PDF-1.4')


def escrever_xls(linhas, corte=None):
    """.xls mínimo (OLE2 + BIFF8). corte: parte a tabela de textos neste byte, no meio das letras de um texto."""
    textos, cel = [], b''
    for i, linha in enumerate(linhas):
        for j, v in enumerate(linha):
            if isinstance(v, str):
                textos.append(v)
                cel += struct.pack('<HHHHHI', 0xFD, 10, i, j, 0, len(textos) - 1)
            elif v == int(v):
                cel += struct.pack('<HHHHHI', 0x27E, 10, i, j, 0, (int(v) << 2 & 0xFFFFFFFF) | 2)
            else:
                cel += struct.pack('<HHHHHd', 0x203, 14, i, j, 0, v)
    sst = struct.pack('<II', len(textos), len(textos)) + b''.join(struct.pack('<HB', len(t), 1) + t.encode('utf-16le') for t in textos)
    pedacos = [sst] if corte is None else [sst[:corte], b'\x01' + sst[corte:]]
    w = struct.pack('<HHHH', 0x809, 4, 0x600, 5)
    w += b''.join(struct.pack('<HH', 0xFC if i == 0 else 0x3C, len(p)) + p for i, p in enumerate(pedacos)) + struct.pack('<HH', 0xA, 0)
    w += struct.pack('<HHHH', 0x809, 4, 0x600, 0x10) + cel + struct.pack('<HH', 0xA, 0)
    w += b'\0' * (max(4096, -(-len(w) // 512) * 512) - len(w))
    n = len(w) // 512
    fat = [0xFFFFFFFD, 0xFFFFFFFE] + [i + 3 for i in range(n - 1)] + [0xFFFFFFFE]
    fat += [0xFFFFFFFF] * (128 - len(fat))

    def entrada(nome, tipo, inicio, tamanho):
        b = nome.encode('utf-16le')
        return b.ljust(64, b'\0') + struct.pack('<HB', len(b) + 2, tipo) + b'\0' * 49 + struct.pack('<IQ', inicio, tamanho)
    cab = xls.ASSINATURA + b'\0' * 16 + struct.pack('<HHHHH', 62, 3, 0xFFFE, 9, 6) + b'\0' * 10
    cab += struct.pack('<IIIIIIII', 1, 1, 0, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0) + struct.pack('<109I', 0, *[0xFFFFFFFF] * 108)
    diretorio = (entrada('Root Entry', 5, 0xFFFFFFFE, 0) + entrada('Workbook', 2, 2, len(w))).ljust(512, b'\0')
    return cab + struct.pack('<128I', *fat) + diretorio + w


def test_xls_textos_numeros_e_tabela_partida():
    linhas = [['Código', 'Descrição'], [], ['1', 'COCA', 2.0, 12.55]]
    assert xls.linhas(escrever_xls(linhas)) == linhas
    assert xls.linhas(escrever_xls(linhas, corte=8 + 3 + 4)) == linhas
    for ruim in (b'', b'nada', xls.ASSINATURA, xls.ASSINATURA + b'\xff' * 3000, escrever_xls(linhas)[:900]):
        with pytest.raises(xls.XlsInvalido):
            xls.linhas(ruim)


def test_xls_do_gourmet_da_o_mesmo_que_o_papel():
    linhas = []
    for linha in relatorio().split('\n'):
        m = leitor.PRODUTO.fullmatch(' '.join(linha.split()))
        if m:
            linhas.append([m.group(1), m.group(2), *(float(leitor._numero(x)) for x in m.groups()[2:])])  # pylint: disable=protected-access
        else:
            linhas.append([linha] if linha else [])
    assert leitor.interpretar(leitor.linhas_do_arquivo(escrever_xls(linhas))) == leitor.interpretar(relatorio().split('\n'))


# ---------------------------------------------------------------- gravação
@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(banco, 'DB', tmp_path / 'b.sqlite3')
    monkeypatch.setattr(fechamentos, '_mudas', {})
    c = banco.conectar()
    c.executescript(banco.ESQUEMA)
    pasta = tmp_path / 'fech'
    pasta.mkdir()
    banco.gravar_preferencia(c, 'fechamentos_pasta', str(pasta))
    yield c, pasta
    c.close()


def _vendas(c):
    return [tuple(r) for r in c.execute('SELECT dia, turno, dinheiro, debito, credito, pix FROM vendas ORDER BY dia, turno')]


def test_importa_uma_vez_so_e_soma_dois_caixas_do_mesmo_turno(base):
    c, pasta = base
    (pasta / 'a.prn').write_bytes(bobina(relatorio()))
    (pasta / 'b.prn').write_bytes(bobina(relatorio()))                       # impresso duas vezes
    (pasta / 'c.prn').write_bytes(bobina(relatorio(numero=11)))
    (pasta / 'pedido.prn').write_bytes(b'2 x salada')
    assert fechamentos.pendente(c)
    assert fechamentos.importar(c) == {'novos': 2, 'problema': ''}
    assert not fechamentos.pendente(c)
    assert fechamentos.importar(c)['novos'] == 0
    assert not _vendas(c) and not c.execute('SELECT * FROM vendas_pessoas').fetchall()   # só a planilha vira venda
    r = fechamentos.resumo(c, '2026-12-01', '2026-12-31')
    assert [(f['vendido'], f['planilha'], f['diferenca_planilha']) for f in r['lista']] == [(125000, None, None)] * 2
    assert r['produtos'][0] == {'codigo': '333', 'nome': 'BUFFET FIN', 'qtd': 20.0, 'total': 160000}
    assert len(r['estornos']) == 4
    assert [p['arquivo'] for p in r['problemas']] == ['pedido.prn']


def test_planilha_manda_e_o_fechamento_vira_conferencia(base):
    c, pasta = base
    (pasta / 'a.prn').write_bytes(bobina(relatorio()))
    fechamentos.importar(c)
    mes = {'periodo': '2026-12', 'inicio': '2026-12-07', 'fim': '2027-01-06', 'arquivo': 'x.xlsx', 'aba': 'a', 'avisos': [], 'pessoas': {},
           'vendas': {'2026-12-20': {'almoco': {'dinheiro': 125100, 'debito': 0, 'credito': 0, 'pix': 0}}}}
    tela.imp._gravar_mes(c, mes, 'agora')  # pylint: disable=protected-access
    for _ in range(2):                      # ler de novo não apaga o que é da planilha
        fechamentos.importar(c)
        assert _vendas(c) == [('2026-12-20', 'almoco', 125100, 0, 0, 0)]
    f = fechamentos.resumo(c, '2026-12-01', '2026-12-31')['lista'][0]
    assert (f['planilha'], f['diferenca_planilha']) == (125100, 100)
    tela.imp._gravar_mes(c, mes | {'vendas': {}}, 'agora')  # pylint: disable=protected-access
    fechamentos.importar(c)
    assert not _vendas(c)                   # o dia saiu da planilha: o fechamento não entra no lugar


def test_tira_das_vendas_o_que_a_primeira_versao_copiou(base):
    c, pasta = base
    (pasta / 'a.prn').write_bytes(bobina(relatorio()))
    fechamentos.importar(c)
    for turno, dia in (('almoco', '2026-12-20'), ('janta', '2026-12-19')):
        c.execute('INSERT INTO vendas(dia, turno, dinheiro, debito, credito, pix) VALUES(?,?,1,1,1,1)', (dia, turno))
        c.execute('INSERT INTO vendas_pessoas(dia, buffet) VALUES(?,5)', (dia,))
    c.executemany('INSERT INTO fechamentos_usados(dia, turno) VALUES(?,?)', [('2026-12-20', 'almoco'), ('2026-12-20', 'pessoas')])
    c.execute("UPDATE fechamentos_arquivos SET assinatura='1' || substr(assinatura, 2)")      # lido pela versão antiga
    assert lucro.lucro(c, {'mes': '2026-12'})['reler']['vendas']
    fechamentos.importar(c)
    assert _vendas(c) == [('2026-12-19', 'janta', 1, 1, 1, 1)]
    assert [r[0] for r in c.execute('SELECT dia FROM vendas_pessoas')] == ['2026-12-19']


def test_turno_escolhido_na_tela_fica(base, monkeypatch):
    c, pasta = base
    (pasta / 'a.prn').write_bytes(bobina(relatorio()))
    fechamentos.importar(c)
    ident = c.execute('SELECT id FROM fechamentos').fetchone()[0]
    tela.turno_do_fechamento(c, {'id': ident, 'turno': 'janta'})
    monkeypatch.setattr(fechamentos, 'VERSAO_LEITOR', 9)      # leitor melhorado: relê tudo e mantém a escolha
    assert fechamentos.importar(c)['novos'] == 1
    assert c.execute('SELECT turno FROM fechamentos').fetchone()[0] == 'janta'
    ident = c.execute('SELECT id FROM fechamentos').fetchone()[0]
    fechamentos.definir_turno(c, ident, 'fora')
    assert fechamentos.resumo(c, '2026-12-01', '2026-12-31')['lista'][0]['turno'] == 'fora'
    for errado in ((ident, 'noite'), (999, 'janta')):
        with pytest.raises(ValueError):
            fechamentos.definir_turno(c, *errado)


def test_xls_na_pasta_dos_caixas_e_outro_xls_sem_barulho(base, tmp_path):
    c, _ = base
    caixas = tmp_path / 'CAIXA' / 'CAIXA 2026'
    caixas.mkdir(parents=True)
    banco.gravar_preferencia(c, 'vendas_pasta', str(caixas.parent))
    (caixas / 'Fechamento do Caixa 10.xls').write_bytes(escrever_xls([[x] if x else [] for x in relatorio().split('\n')]))
    (caixas / 'lista velha.xls').write_bytes(escrever_xls([['compras']]))
    assert fechamentos.importar(c)['novos'] == 1
    assert not fechamentos.resumo(c, '2026-12-01', '2026-12-31')['problemas']


def test_pasta_fora_do_ar_avisa_sem_travar_nem_apagar(base, monkeypatch):
    c, pasta = base
    (pasta / 'a.prn').write_bytes(bobina(relatorio()))
    fechamentos.importar(c)
    monkeypatch.setattr(fechamentos, 'ESPERA_REDE', 0.05)
    monkeypatch.setattr(fechamentos, '_varrer', lambda *a: time.sleep(1))
    assert 'não está respondendo' in fechamentos.importar(c)['problema']
    inicio = time.monotonic()
    assert not fechamentos.pendente(c)
    assert time.monotonic() - inicio < 0.04 and c.execute('SELECT COUNT(*) FROM fechamentos').fetchone()[0] == 1


def test_rotas_so_com_a_pasta_dos_fechamentos(base, monkeypatch):
    c, pasta = base
    (pasta / 'a.prn').write_bytes(bobina(relatorio()))
    assert lucro.lucro(c, {'mes': '2026-12'})['reler']['vendas']
    assert tela.importar(c, {})['fechamentos']['novos'] == 1
    r = tela.vendas(c, {'inicio': '2026-12-01', 'fim': '2026-12-31'})
    assert r['total'] == 0 and not r['importacao']['pendente'] and 'fechamentos' not in r
    monkeypatch.setattr(tela, 'date', type('Hoje', (date,), {'today': classmethod(lambda cls: date(2026, 12, 29))}))
    assert len(tela.leituras(c, {})['fechamentos']['lista']) == 1


# ---------------------------------------------------------------- ajudante de impressão (compila e usa de verdade)
CSC = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'


def _porta_livre():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _esperar(condicao, segundos=20):
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        if condicao():
            return True
        time.sleep(0.1)
    return False


def _imprimir(porta, dados):
    with socket.create_connection(('127.0.0.1', porta), timeout=10) as s:
        s.sendall(dados)


@pytest.fixture(scope='module')
def programa(tmp_path_factory):
    if not CSC.exists():
        pytest.skip('sem o compilador do .NET Framework')
    exe = tmp_path_factory.mktemp('ajudante') / 'Ajudante.exe'
    subprocess.run([str(CSC), '/nologo', '/codepage:65001', '/target:winexe', f'/out:{exe}', '/r:System.Windows.Forms.dll',
                    '/r:System.Drawing.dll', str(RAIZ / 'ajudante-impressao' / 'AjudanteImpressao.cs')], check=True, capture_output=True)
    return exe


@pytest.fixture
def ajudante(programa, tmp_path):
    """Liga o ajudante com uma 'impressora' que é um arquivo."""
    abertos = []

    def ligar(impressora_=None, modo='igual', destino='', nome='aj', extra=''):
        porta, pasta = _porta_livre(), tmp_path / nome
        pasta.mkdir(exist_ok=True)
        papel = tmp_path / f'papel-{nome}.bin'
        (pasta / 'config.txt').write_text(f'impressora={impressora_ or "arquivo:" + str(papel)}\nporta={porta}\nmodo={modo}\ndestino={destino}\n{extra}',
                                          encoding='utf-8')
        p = subprocess.Popen([str(programa), str(pasta / 'config.txt'), '--sem-icone'])  # pylint: disable=consider-using-with
        abertos.append(p)
        assert _esperar(lambda: (pasta / 'ajudante.log').exists() and 'Aberto' in (pasta / 'ajudante.log').read_text(encoding='utf-8-sig'))
        return porta, pasta, papel, p
    yield ligar
    for p in abertos:
        p.kill()
        p.wait()


def test_ajudante_salva_imprime_igual_e_leva_para_outra_pasta(ajudante, tmp_path, base):
    c, destino = base
    porta, pasta, papel, _ = ajudante(destino=destino)
    um, dois = bobina(relatorio()), b'pedido da cozinha\n\x1dVB\x00'
    _imprimir(porta, um)
    _imprimir(porta, b'')
    _imprimir(porta, dois)
    assert _esperar(lambda: papel.exists() and papel.stat().st_size == len(um + dois))
    assert papel.read_bytes() == um + dois                                  # o papel sai byte por byte igual, em ordem
    assert _esperar(lambda: len(list(destino.glob('*.prn'))) == 2)
    assert [p.read_bytes() for p in pasta.glob('fechamento-10-*.prn')] == [um]
    assert len(list(pasta.glob('impressao-*.prn'))) == 1
    assert _esperar(lambda: not list((pasta / 'fila').iterdir()))
    assert fechamentos.importar(c)['novos'] == 1
    assert tmp_path.exists()


def test_ajudante_guarda_quando_a_impressora_some_e_imprime_depois(ajudante, tmp_path):
    dados = bobina(relatorio())
    porta, pasta, papel, p = ajudante(impressora_='Impressora que nao existe 123')
    _imprimir(porta, dados)
    assert _esperar(lambda: 'Não imprimiu' in (pasta / 'ajudante.log').read_text(encoding='utf-8-sig'))
    assert len(list((pasta / 'fila').glob('*.imp'))) == 1 and list(pasta.glob('fechamento-10-*.prn'))
    p.kill()
    p.wait()
    (pasta / 'ajudante.log').unlink()
    ajudante()                                                              # impressora trocada: sai o que estava esperando
    assert _esperar(lambda: papel.exists() and papel.read_bytes() == dados)
    assert tmp_path.exists()


def test_ajudante_modo_texto_vira_papel_de_bobina(ajudante):
    porta, pasta, papel, _ = ajudante(modo='texto')
    folha = '\r\n' * 6 + '\r\n'.join('     ' + x if x else '' for x in relatorio().split('\n')) + '\r\n\x0c'
    _imprimir(porta, folha.encode('cp1252'))
    assert _esperar(lambda: papel.exists() and papel.read_bytes().endswith(b'\x1dVB\x00'))
    assert papel.read_bytes().startswith(b'\x1b@\x1bt\x02Empresa de Teste')
    esperado = leitor.interpretar(relatorio().split('\n'))
    for arquivo in (papel, *pasta.glob('fechamento-10-*.prn')):             # o papel e a cópia dizem a mesma coisa
        assert leitor.interpretar(leitor.linhas_do_arquivo(arquivo.read_bytes())) == esperado


# ---------------------------------------------------------------- dois computadores no caixa
CODIGO = 'ABCD-2345'


def _pc1(rede, codigo=CODIGO):
    return f'papel=principal\npc=PC 1\ncodigo={codigo}\nporta_rede={rede}\nescuta=127.0.0.1\n'     # sem abrir para a rede


def _pc2(rede, codigo=CODIGO, numero=2):
    return f'papel=caixa\npc=PC {numero}\nservidor=127.0.0.1\ncodigo={codigo}\nporta_rede={rede}\n'


def _registro(pasta):
    return (pasta / 'ajudante.log').read_text(encoding='utf-8-sig')


def _testar(programa, pasta):
    return subprocess.run([str(programa), str(pasta / 'config.txt'), '--testar-ligacao'], check=False, timeout=30).returncode


def test_dois_caixas_cada_um_na_sua_impressora_e_o_pc1_junta(programa, ajudante, base):
    c, _ = base
    rede = _porta_livre()
    p1, pasta1, papel1, _ = ajudante(nome='pc1', extra=_pc1(rede))
    p2, pasta2, papel2, _ = ajudante(nome='pc2', extra=_pc2(rede))
    assert _testar(programa, pasta2) == 0
    um, dois = bobina(relatorio(numero=20)), bobina(relatorio(numero=21))
    _imprimir(p1, um)
    _imprimir(p2, dois)
    _imprimir(p2, b'O MOINHO - TESTE DO AJUDANTE\n')                        # teste: sai no papel e não vira fechamento
    assert _esperar(lambda: list((pasta1 / 'PC 2').glob('fechamento-21-*.prn')))
    assert [p.read_bytes() for p in (pasta1 / 'PC 2').iterdir()] == [dois]
    assert _esperar(lambda: papel1.exists() and papel1.read_bytes() == um)
    assert _esperar(lambda: papel2.exists() and papel2.read_bytes().startswith(dois + b'O MOINHO'))
    assert papel1.read_bytes() == um                                        # o do PC 2 não sai na impressora do PC 1
    assert len(list(pasta2.glob('*.prn'))) == 1
    banco.gravar_preferencia(c, 'fechamentos_pasta', str(pasta1))
    assert fechamentos.importar(c) == {'novos': 2, 'problema': ''}
    lista = fechamentos.resumo(c, '2026-12-01', '2026-12-31')['lista']
    assert {f['numero']: f['origem'] for f in lista} == {20: 'PC 1', 21: 'PC 2'}


def test_principal_sem_caixa_recebe_de_varios(ajudante, base):
    c, _ = base
    rede = _porta_livre()
    _, principal, _, _ = ajudante(nome='pc1', extra=_pc1(rede) + 'impressora=\n')
    for n in (2, 3, 9):
        porta, *_ = ajudante(nome=f'pc{n}', extra=_pc2(rede, numero=n))
        _imprimir(porta, bobina(relatorio(numero=n)))
    assert _esperar(lambda: len(list(principal.glob('PC ?/*.prn'))) == 3)
    assert not list(principal.glob('*.prn'))
    banco.gravar_preferencia(c, 'fechamentos_pasta', str(principal))
    assert fechamentos.importar(c)['novos'] == 3
    lista = fechamentos.resumo(c, '2026-12-01', '2026-12-31')['lista']
    assert {f['numero']: f['origem'] for f in lista} == {2: 'PC 2', 3: 'PC 3', 9: 'PC 9'}


def test_pc1_desligado_guarda_e_entrega_depois_sem_repetir(ajudante):
    rede, dados = _porta_livre(), bobina(relatorio())
    p2, pasta2, papel2, processo = ajudante(nome='pc2', extra=_pc2(rede))
    _imprimir(p2, dados)
    assert _esperar(lambda: papel2.exists() and papel2.read_bytes() == dados)
    assert _esperar(lambda: 'não foi' in _registro(pasta2)) and not (pasta2 / 'entregues.txt').exists()
    processo.kill()
    processo.wait()
    _, pasta1, papel1, _ = ajudante(nome='pc1', extra=_pc1(rede))
    for _ in range(2):                                                      # na segunda vez a confirmação "se perdeu"
        (pasta2 / 'entregues.txt').unlink(missing_ok=True)
        (pasta2 / 'ajudante.log').unlink()
        *_, processo = ajudante(nome='pc2', extra=_pc2(rede))
        assert _esperar((pasta2 / 'entregues.txt').exists)
        processo.kill()
        processo.wait()
    assert [p.read_bytes() for p in (pasta1 / 'PC 2').iterdir()] == [dados] and not papel1.exists()


def test_pc1_recusa_codigo_errado_e_conversa_estranha(programa, ajudante):
    rede = _porta_livre()
    _, pasta1, _, _ = ajudante(nome='pc1', extra=_pc1(rede))
    p2, pasta2, _, _ = ajudante(nome='pc2', extra=_pc2(rede, 'ZZZZ-9999'))
    assert _testar(programa, pasta2) == 3
    _imprimir(p2, bobina(relatorio()))
    assert _esperar(lambda: 'código de ligação está errado' in _registro(pasta2))
    for lixo in (b'GET / HTTP/1.1\r\n\r\n', b'arquivo|PC 2|..\\\\x.prn|3|a|b\n', b'x' * 5000, b'|\n', b'\n'):
        with socket.create_connection(('127.0.0.1', rede), timeout=10) as s:
            assert s.recv(100).startswith(b'OMOINHO1 ')
            s.sendall(lixo)
            s.shutdown(socket.SHUT_WR)
            try:
                assert b'VAI' not in s.recv(100)
            except ConnectionError:
                pass
    assert not (pasta1 / 'PC 2').exists()
    (pasta2 / 'config.txt').write_text(_pc2(rede), encoding='utf-8')
    assert _testar(programa, pasta2) == 0                                   # continua atendendo


def test_acha_sozinho_a_pasta_do_ajudante_deste_computador(base, tmp_path, monkeypatch):
    c, escolhida = base
    propria = tmp_path / 'Fechamentos O Moinho'
    monkeypatch.setattr(fechamentos, 'PASTA_AJUDANTE', propria)
    assert fechamentos.pasta_fechamentos(c) == str(escolhida)
    banco.gravar_preferencia(c, 'fechamentos_pasta', '')
    assert fechamentos.pasta_fechamentos(c) == ''
    propria.mkdir()
    (propria / 'config.txt').write_text(_pc2(1), encoding='utf-8')
    assert fechamentos.pasta_fechamentos(c) == ''                           # no PC 2 não há nada para ler
    (propria / 'config.txt').write_text(_pc1(1), encoding='utf-8')
    assert fechamentos.pasta_fechamentos(c) == str(propria)
