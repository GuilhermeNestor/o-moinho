"""Importa as planilhas de caixa de uma pasta para o banco (vendas por dia e turno, pessoas por dia).

Importar de novo não duplica: cada mês da empresa encontrado nas planilhas substitui o que já estava
gravado naquele mês. Meses que não estão na pasta não são tocados. As planilhas nunca são alteradas.
Se o mesmo mês aparece em duas planilhas, fica a que tem mais dias lançados (e as duas aparecem nos avisos).
"""
from datetime import datetime
import json
from pathlib import Path
import re

from moinho.vendas import caixa, xlsx

MAX_ARQUIVOS = 400


def _planilhas(pasta):
    raiz = Path(pasta)
    if not str(pasta or '').strip():
        raise ValueError('Escolha em Configurações a pasta das planilhas de caixa.')
    if not raiz.is_dir():
        raise ValueError(f'A pasta das planilhas de caixa não foi encontrada: {raiz}')
    # A pasta central tem uma pasta por ano, com os caixas e a planilha de boletos do ano, que não é de caixa.
    achados = sorted(p for p in raiz.rglob('*.xlsx') if p.is_file() and not p.name.lower().startswith(('~$', 'boletos')))
    return raiz, achados[:MAX_ARQUIVOS]


def assinatura(p):
    """Tamanho e data de alteração: muda quando a planilha é salva."""
    st = p.stat()
    return f'{st.st_size}:{st.st_mtime_ns}'


def _ano_da_pasta(raiz, p):
    """Ano escrito na pasta mais próxima do arquivo, até a pasta central ('CAIXA 2027/Caixas' -> 2027)."""
    for nome in (*reversed(p.relative_to(raiz).parts[:-1]), raiz.name):
        anos = set(re.findall(r'(?<!\d)20\d\d(?!\d)', nome))
        if anos:
            return int(anos.pop()) if len(anos) == 1 else None
    return None


def _dias(res):
    return len(set(res['vendas']) | set(res['pessoas']))


def ler_pasta(pasta, inicio_mes):
    """(meses escolhidos {periodo: resultado}, ignorados [{arquivo, motivo}], assinaturas {arquivo: assinatura})."""
    raiz, arquivos = _planilhas(pasta)
    meses, ignorados, assinaturas = {}, [], {}
    for p in arquivos:
        nome = str(p.relative_to(raiz))
        assinaturas[nome] = assinatura(p)
        if p.stat().st_size > xlsx.MAX_ARQUIVO:
            ignorados.append({'arquivo': nome, 'motivo': 'arquivo grande demais para ser uma planilha de caixa'})
            continue
        try:
            abas = xlsx.ler(p)
        except xlsx.PlanilhaInvalida as e:
            ignorados.append({'arquivo': nome, 'motivo': str(e)})
            continue
        caixas, outras, lidas = 0, [], []
        for aba, cel in abas.items():
            res = caixa.interpretar(aba, cel, p.stem, inicio_mes, _ano_da_pasta(raiz, p))
            if res is None:
                outras.append((aba, cel))
                continue
            caixas += 1
            if 'erro' in res:
                if res['erro'] != 'sem vendas lançadas':
                    ignorados.append({'arquivo': nome, 'aba': aba, 'motivo': res['erro']})
                continue
            res.update(arquivo=nome, aba=aba, modificado=p.stat().st_mtime, eventos=[])
            lidas.append(res)
        if len(lidas) == 1:      # abas a mais (eventos) só quando o arquivo tem um mês só
            for aba, cel in outras:
                eventos, avisos = caixa.interpretar_eventos(aba, cel, lidas[0]['periodo'], inicio_mes)
                lidas[0]['eventos'] += eventos
                lidas[0]['avisos'] += avisos
        for res in lidas:
            atual = meses.get(res['periodo'])
            if atual is None:
                meses[res['periodo']] = res
                continue
            fica, sai = (res, atual) if (_dias(res), res['modificado']) > (_dias(atual), atual['modificado']) else (atual, res)
            meses[res['periodo']] = fica
            ignorados.append({'arquivo': sai['arquivo'], 'aba': sai['aba'],
                              'motivo': f'o mês {res["periodo"][5:]}/{res["periodo"][:4]} também está em '
                                        f'{fica["arquivo"]} ({fica["aba"]}), que tem mais dias lançados ({_dias(fica)} contra {_dias(sai)})'})
        if not caixas:
            ignorados.append({'arquivo': nome, 'motivo': 'não está no formato da planilha de caixa (DATA, TIPO, DINHEIRO...)'})
    return meses, ignorados, assinaturas


def _gravar_mes(c, res, agora):
    c.execute('DELETE FROM vendas WHERE dia BETWEEN ? AND ?', (res['inicio'], res['fim']))
    c.execute('DELETE FROM vendas_pessoas WHERE dia BETWEEN ? AND ?', (res['inicio'], res['fim']))
    # o mês passa a ser da planilha: os fechamentos só completam os dias que ela não tem
    c.execute('DELETE FROM fechamentos_usados WHERE dia BETWEEN ? AND ?', (res['inicio'], res['fim']))
    for dia, turnos in res['vendas'].items():
        for turno, v in turnos.items():
            if any(v.values()):
                c.execute('INSERT INTO vendas(dia, turno, dinheiro, debito, credito, pix) VALUES(?,?,?,?,?,?)',
                          (dia, turno, v['dinheiro'], v['debito'], v['credito'], v['pix']))
    for dia, p in res['pessoas'].items():
        c.execute(f'INSERT INTO vendas_pessoas(dia, {", ".join(caixa.PESSOAS)}) VALUES(?{",?" * len(caixa.PESSOAS)})',
                  (dia, *(p.get(t, 0) for t in caixa.PESSOAS)))
    c.execute('DELETE FROM vendas_eventos WHERE periodo=?', (res['periodo'],))
    for e in res.get('eventos', []):
        c.execute('INSERT INTO vendas_eventos(periodo, dia, descricao, valor, tipo, arquivo, aba) VALUES(?,?,?,?,?,?,?)',
                  (res['periodo'], e['dia'], e['descricao'], e['valor'], e['tipo'], res['arquivo'], e['aba']))
    total = sum(sum(v.values()) for t in res['vendas'].values() for v in t.values())
    total += sum(e['valor'] for e in res.get('eventos', []) if e['tipo'] == 'evento')
    pessoas = sum(sum(p.values()) for p in res['pessoas'].values())
    c.execute('''INSERT INTO vendas_importacao(periodo, inicio, fim, arquivo, aba, dias, total, pessoas, avisos, importado)
                 VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(periodo) DO UPDATE SET inicio=excluded.inicio, fim=excluded.fim,
                 arquivo=excluded.arquivo, aba=excluded.aba, dias=excluded.dias, total=excluded.total,
                 pessoas=excluded.pessoas, avisos=excluded.avisos, importado=excluded.importado''',
              (res['periodo'], res['inicio'], res['fim'], res['arquivo'], res['aba'], _dias(res), total, pessoas,
               json.dumps(res['avisos'], ensure_ascii=False), agora))
    return total


def importar(c, pasta, inicio_mes):
    """Lê a pasta e grava. Devolve o resumo para a tela."""
    meses, ignorados, assinaturas = ler_pasta(pasta, inicio_mes)
    agora = datetime.now().isoformat(timespec='seconds')
    for periodo in sorted(meses):
        _gravar_mes(c, meses[periodo], agora)
    c.execute('DELETE FROM vendas_arquivos')
    c.executemany('INSERT INTO vendas_arquivos(arquivo, assinatura) VALUES(?,?)', sorted(assinaturas.items()))
    c.execute('''INSERT INTO preferencias(chave, valor) VALUES('vendas_ignorados', ?)
                 ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor''', (json.dumps(ignorados, ensure_ascii=False),))
    return {'meses': len(meses), 'dias': sum(_dias(r) for r in meses.values()),
            'ignorados': ignorados, 'importado': agora}


def pendente(c, pasta):
    """True se alguma planilha da pasta mudou (ou é nova) desde a última importação. Não grava nada."""
    try:
        raiz, arquivos = _planilhas(pasta)
    except ValueError:
        return False
    antes = dict(c.execute('SELECT arquivo, assinatura FROM vendas_arquivos').fetchall())
    return any(antes.get(str(p.relative_to(raiz))) != assinatura(p) for p in arquivos)
