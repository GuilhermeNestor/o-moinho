"""Reconhece o que foi colado em Lançar despesa: chaves de nota fiscal (NF-e), links de cupom de mercado (NFC-e)
ou o texto da página de um cupom. Não grava nada e não consulta nada."""
from moinho.fiscal import cupom, fila
from moinho.nucleo.chave import chave_nfe


def _e_cupom(chave):
    """A chave é de cupom (modelo 65)? Sozinha ela não basta: o código de verificação só vem no QR code."""
    try:
        return bool(chave_nfe(chave, ('65',)))
    except ValueError:
        return False


def identificar(texto):
    """{'pagina', 'chaves', 'cupons', 'sem_link', 'invalidas'}.

    pagina: o texto é a página de um cupom; chaves: NF-e; cupons: links do QR code; sem_link: chaves de cupom sem o
    link; invalidas: o que parece chave ou link, mas não serve. Repetidos aparecem uma vez."""
    if not isinstance(texto, str):
        raise ValueError('Cole a chave da nota ou o link do cupom em texto.')
    if len(texto) > cupom.LIMITE:
        raise ValueError('Texto grande demais. Cole menos de cada vez.')
    r = {'pagina': False, 'chaves': [], 'cupons': [], 'sem_link': [], 'invalidas': []}
    if 'Qtde' in texto and cupom.ITEM_RX.search(cupom.texto_da_pagina(texto)):
        r['pagina'] = True
        return r
    texto = cupom.consertar_links(texto)
    for m in cupom.LINK_RX.finditer(texto):
        link = cupom.achar_link(m.group(0))
        r['cupons' if link else 'invalidas'].append(link or m.group(0)[:200])
    validas, ruins = fila.extrair_chaves(cupom.LINK_RX.sub('\n', texto))
    r['chaves'] = validas
    for x in ruins:
        r['sem_link' if _e_cupom(x) else 'invalidas'].append(x)
    return {k: v if k == 'pagina' else list(dict.fromkeys(v)) for k, v in r.items()}


def prever(c, chaves, agora=None):
    """Quantas dessas notas são consultadas já e quantas esperam na fila (o limite é o da SEFAZ, não muda aqui)."""
    novas = [k for k in chaves if not c.execute('SELECT 1 FROM fila_sefaz WHERE chave=? UNION SELECT 1 FROM purchases '
                                                'WHERE ref=?', (k, k)).fetchone()]
    livres = 0
    if fila.combinado_rms(c) and not fila.limite_esgotado(agora):
        antes = c.execute("SELECT COUNT(*) FROM fila_sefaz WHERE situacao IN ('na_fila','consultando') "
                          "AND proxima_tentativa=''").fetchone()[0]
        livres = max(0, fila.estado_limite(agora)['restantes'] - antes)
    ja = min(livres, len(novas))
    return {'novas': len(novas), 'conhecidas': len(chaves) - len(novas), 'agora': ja, 'depois': len(novas) - ja}
