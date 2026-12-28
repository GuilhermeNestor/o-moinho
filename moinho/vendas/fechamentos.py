"""Leva os fechamentos de caixa do Gourmet (.xls exportado ou .prn do ajudante de impressão) para as vendas.

* Cada caixa entra uma vez só (número + abertura). O mesmo caixa em outro arquivo só substitui se for mais novo.
* A planilha de caixa manda: dia que já tem venda na planilha fica com a planilha, e o fechamento serve de
  conferência. Dia que não está na planilha recebe a venda dos fechamentos.
* O turno sai do horário; a escolha feita na tela vale mais e não se perde numa nova leitura.
Os arquivos nunca são alterados.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import threading
import time

from moinho.nucleo.banco import ler_preferencia
from moinho.vendas import fechamento as leitor
from moinho.vendas.caixa import PESSOAS

VERSAO_LEITOR = 1                  # mude quando a leitura melhorar: todos os arquivos são lidos de novo
MAX_ARQUIVOS = 8000
MAX_TAMANHO = 20 * 1024 * 1024
ESPERA_REDE = 4                    # segundos: pasta de outro computador desligado não pode travar a tela
DESCANSO = 300                     # segundos sem procurar de novo numa pasta que não respondeu
PASTA_AJUDANTE = Path(os.environ.get('SystemDrive', 'C:') + '\\') / 'Fechamentos O Moinho'    # criada pelo Instalar.bat
_mudas = {}                        # {pasta: quando não respondeu}
FORMAS = ('dinheiro', 'debito', 'credito', 'pix')
TURNOS = ('cafe', 'almoco', 'tarde', 'janta')
FORA = 'fora'                      # fechamento que o usuário mandou não usar
CAMPOS = ('numero', 'abertura', 'fechamento', 'usuario', 'dia', 'turno', 'total', *FORMAS, 'a_prazo', 'descontos',
          'diferenca', 'ticket', 'estornado')
CONTAGENS = ('buffet', 'rodizio', 'chuleta', 'marmita', 'meias')


def _principal(pasta):
    """True se a pasta é a do ajudante de impressão do PC 1, que recebe também os fechamentos dos outros (PC 2 a PC 9)."""
    try:
        return 'papel=principal' in (Path(pasta) / 'config.txt').read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeDecodeError):
        return False


def pasta_fechamentos(c):
    """Pasta escolhida em Configurações; sem escolha, a do ajudante instalado neste computador."""
    return ler_preferencia(c, 'fechamentos_pasta', '') or (str(PASTA_AJUDANTE) if _principal(PASTA_AJUDANTE) else '')


def _origem(arquivo, pasta, principal):
    """De qual computador veio a impressão: 'PC 1', ou o nome da subpasta em que chegam as dos outros ('PC 2'...)."""
    try:
        partes = Path(arquivo).relative_to(pasta).parts if pasta else ()
    except ValueError:
        return ''
    if len(partes) == 2 and re.fullmatch(r'PC [2-9]', partes[0]):
        return partes[0]
    return 'PC 1' if principal and len(partes) == 1 and arquivo.lower().endswith('.prn') else ''


def _varrer(pasta, extensoes):
    achados, pilha = {}, [str(pasta)]
    while pilha and len(achados) < MAX_ARQUIVOS:
        try:
            with os.scandir(pilha.pop()) as entradas:
                for e in entradas:
                    if e.is_dir(follow_symlinks=False):
                        pilha.append(e.path)
                    elif e.name.lower().endswith(extensoes) and not e.name.startswith('~$'):
                        st = e.stat()
                        achados[e.path] = f'{VERSAO_LEITOR}:{st.st_size}:{st.st_mtime_ns}'
        except OSError:
            continue
    return achados


def arquivos(c, insistir=False):
    """({arquivo: assinatura}, problema com a pasta ou ''). Procura .xls na pasta dos caixas e .xls/.prn/.txt na dos
    fechamentos. Não espera mais que alguns segundos por uma pasta da rede."""
    pastas = [(ler_preferencia(c, 'vendas_pasta', ''), ('.xls',)), (pasta_fechamentos(c), ('.xls', '.prn', '.txt'))]
    achados, problema = {}, ''
    for pasta, extensoes in pastas:
        if not pasta:
            continue
        aviso = f'A pasta {pasta} não está respondendo agora. Se ela fica em outro computador, veja se ele está ligado.'
        if not insistir and time.monotonic() - _mudas.get(pasta, -DESCANSO) < DESCANSO:
            problema = aviso
            continue
        r = {}

        def olhar(pasta=pasta, extensoes=extensoes, r=r):
            r['existe'] = Path(pasta).is_dir()
            r['arquivos'] = _varrer(pasta, extensoes) if r['existe'] else {}
        t = threading.Thread(target=olhar, daemon=True)
        t.start()
        t.join(ESPERA_REDE)
        if t.is_alive() or not r.get('existe'):
            problema, _mudas[pasta] = aviso, time.monotonic()
            continue
        _mudas.pop(pasta, None)
        achados.update(r['arquivos'])
    return achados, problema


def _lidos(c):
    return dict(c.execute('SELECT arquivo, assinatura FROM fechamentos_arquivos').fetchall())


def pendente(c):
    """True se há arquivo novo ou alterado. Não grava nada."""
    antes = _lidos(c)
    return any(antes.get(a) != s for a, s in arquivos(c)[0].items())


def _gravar(c, r, arquivo, agora):
    """Grava um fechamento. False se o mesmo caixa já está gravado com um relatório igual ou mais novo."""
    antes = c.execute('SELECT id, fechamento, turno, turno_manual, leitor FROM fechamentos WHERE numero=? AND abertura=?',
                      (r['numero'], r['abertura'])).fetchone()
    if antes and (antes['fechamento'], antes['leitor']) >= (r['fechamento'], VERSAO_LEITOR):
        return False
    manual = antes['turno_manual'] if antes else 0
    if antes:
        if manual:
            r['turno'] = antes['turno']
        c.execute('DELETE FROM fechamentos WHERE id=?', (antes['id'],))
    dados = [r[k] for k in CAMPOS] + [r['pessoas'][k] for k in CONTAGENS]
    dados += [manual, VERSAO_LEITOR, json.dumps(r['avisos'], ensure_ascii=False), arquivo, agora]
    novo = c.execute(f'''INSERT INTO fechamentos({", ".join(CAMPOS + CONTAGENS)}, turno_manual, leitor, avisos, arquivo, importado)
                         VALUES({", ".join("?" * len(dados))})''', dados).lastrowid
    c.executemany('INSERT INTO fechamentos_itens(fechamento_id, codigo, nome, qtd, total) VALUES(?,?,?,?,?)',
                  [(novo, i['codigo'], i['nome'], i['qtd'], i['total']) for i in r['itens']])
    c.executemany('INSERT INTO fechamentos_estornos(fechamento_id, docto, produto, qtd, total, motivo) VALUES(?,?,?,?,?,?)',
                  [(novo, e['docto'], e['produto'], e['qtd'], e['total'], e['motivo']) for e in r['estornos']])
    return True


def _pessoas_do_dia(c, dia):
    r = dict.fromkeys(PESSOAS, 0)
    for f in c.execute('SELECT turno, buffet, rodizio, chuleta, marmita FROM fechamentos WHERE dia=? AND turno<>?', (dia, FORA)):
        noite = f['turno'] == 'janta'
        r['janta' if noite else 'buffet'] += f['buffet']
        r['marmita_janta' if noite else 'marmita_almoco'] += f['marmita']
        r['rodizio'] += f['rodizio']
        r['chuleta'] += f['chuleta']
    return r


def aplicar(c):
    """Refaz a parte das vendas que vem dos fechamentos: só nos dias em que a planilha não tem nada."""
    c.execute("DELETE FROM vendas WHERE (dia, turno) IN (SELECT dia, turno FROM fechamentos_usados)")
    c.execute("DELETE FROM vendas_pessoas WHERE dia IN (SELECT dia FROM fechamentos_usados WHERE turno='pessoas')")
    c.execute('DELETE FROM fechamentos_usados')
    soma = ', '.join(f'SUM({f}) {f}' for f in FORMAS)
    novas = c.execute(f'''SELECT dia, turno, {soma} FROM fechamentos WHERE turno<>? AND dia NOT IN (SELECT dia FROM vendas)
                          GROUP BY dia, turno''', (FORA,)).fetchall()
    for v in novas:
        c.execute('INSERT INTO vendas(dia, turno, dinheiro, debito, credito, pix) VALUES(?,?,?,?,?,?)', tuple(v))
        c.execute('INSERT INTO fechamentos_usados(dia, turno) VALUES(?,?)', (v['dia'], v['turno']))
    dias = [r[0] for r in c.execute('SELECT DISTINCT dia FROM fechamentos WHERE turno<>? AND dia NOT IN (SELECT dia FROM vendas_pessoas)',
                                    (FORA,))]
    for dia in dias:
        p = _pessoas_do_dia(c, dia)
        if any(p.values()):
            c.execute(f'INSERT INTO vendas_pessoas(dia, {", ".join(PESSOAS)}) VALUES(?{",?" * len(PESSOAS)})', (dia, *p.values()))
            c.execute("INSERT INTO fechamentos_usados(dia, turno) VALUES(?,'pessoas')", (dia,))


def importar(c):
    """Lê os arquivos novos ou alterados e refaz as vendas dos dias que não estão na planilha."""
    achados, problema = arquivos(c, insistir=True)
    antes, agora, novos = _lidos(c), datetime.now().isoformat(timespec='seconds'), 0
    for arquivo, assinatura in sorted(achados.items()):
        if antes.get(arquivo) == assinatura:
            continue
        motivo = ''
        try:
            if os.path.getsize(arquivo) > MAX_TAMANHO:
                raise leitor.NaoEFechamento('arquivo grande demais')
            novos += _gravar(c, leitor.interpretar(leitor.linhas_do_arquivo(Path(arquivo).read_bytes())), arquivo, agora)
        except leitor.NaoEFechamento as e:
            # na pasta dos caixas pode haver qualquer .xls: só interessa avisar do que veio da impressão
            motivo = '' if arquivo.lower().endswith('.xls') else str(e)
        except leitor.FechamentoInvalido as e:
            motivo = str(e)
        except OSError as e:                     # aberto em outro programa ou rede fora: tenta de novo na próxima
            assinatura, motivo = '', f'não foi possível abrir agora ({e.__class__.__name__})'
        c.execute('''INSERT INTO fechamentos_arquivos(arquivo, assinatura, motivo) VALUES(?,?,?) ON CONFLICT(arquivo)
                     DO UPDATE SET assinatura=excluded.assinatura, motivo=excluded.motivo''', (arquivo, assinatura, motivo))
    aplicar(c)
    return {'novos': novos, 'problema': problema}


def definir_turno(c, identificador, turno):
    """Corrige o turno de um fechamento, ou tira das vendas ('fora')."""
    if turno not in (*TURNOS, FORA):
        raise ValueError('Turno inválido.')
    if not c.execute('UPDATE fechamentos SET turno=?, turno_manual=1 WHERE id=?', (turno, identificador)).rowcount:
        raise ValueError('Fechamento não encontrado.')
    aplicar(c)


def resumo(c, ini, fim):
    """Fechamentos do período, com a comparação com a planilha, os produtos vendidos e os cancelamentos."""
    usados = {(r['dia'], r['turno']) for r in c.execute('SELECT dia, turno FROM fechamentos_usados')}
    lista = [dict(r) for r in c.execute('SELECT * FROM fechamentos WHERE dia BETWEEN ? AND ? ORDER BY abertura DESC, numero DESC', (ini, fim))]
    grupos, pasta = {}, pasta_fechamentos(c)
    principal = _principal(pasta) if pasta else False
    for f in lista:
        f['origem'] = _origem(f['arquivo'], pasta, principal)
        f['avisos'] = json.loads(f['avisos'] or '[]')
        f['vendido'] = sum(f[k] for k in FORMAS)
        grupos[f['dia'], f['turno']] = grupos.get((f['dia'], f['turno']), 0) + f['vendido']
    for f in lista:
        f['nas_vendas'] = (f['dia'], f['turno']) in usados
        f['planilha'] = f['diferenca_planilha'] = None
        if not f['nas_vendas'] and f['turno'] != FORA:
            p = c.execute('SELECT dinheiro+debito+credito+pix FROM vendas WHERE dia=? AND turno=?', (f['dia'], f['turno'])).fetchone()
            f['planilha'] = p[0] if p else 0
            f['diferenca_planilha'] = f['planilha'] - grupos[f['dia'], f['turno']]
    filtro = 'JOIN fechamentos f ON f.id=x.fechamento_id WHERE f.dia BETWEEN ? AND ? AND f.turno<>?'
    produtos = [dict(r) for r in c.execute(f'''SELECT x.codigo, MAX(x.nome) nome, ROUND(SUM(CAST(x.qtd AS REAL)), 3) qtd, SUM(x.total) total
        FROM fechamentos_itens x {filtro} GROUP BY x.codigo ORDER BY total DESC, nome''', (ini, fim, FORA))]
    estornos = [dict(r) for r in c.execute(f'''SELECT f.dia, f.numero, x.docto, x.produto, CAST(x.qtd AS REAL) qtd, x.total, x.motivo
        FROM fechamentos_estornos x {filtro} ORDER BY x.total DESC, x.id''', (ini, fim, FORA))]
    problemas = [{'arquivo': Path(r['arquivo']).name, 'motivo': r['motivo']} for r in
                 c.execute("SELECT arquivo, motivo FROM fechamentos_arquivos WHERE motivo<>'' ORDER BY arquivo DESC LIMIT 50")]
    return {'lista': lista, 'produtos': produtos, 'estornos': estornos, 'problemas': problemas}
