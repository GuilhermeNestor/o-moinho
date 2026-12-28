"""Rotas da fila de consultas à SEFAZ (tela Lançar despesa)."""
from moinho.fiscal import fila
from moinho.fiscal.identificar import identificar, prever
from moinho.rotas import get, post


@get('/api/fila')
def _fila(c, q):
    """A fila inteira: itens, pausa, consultas restantes e combinado com o RMS."""
    return fila.estado(c)


@post('/api/identificar')
def _identificar(c, o):
    """Diz o que foi colado (notas, cupons) e quantas notas são consultadas agora. Não grava nada."""
    r = identificar(o.get('texto'))
    r['previsao'] = prever(c, r['chaves'])
    return r


@post('/api/fila/adicionar')
def _adicionar(c, o):
    """Põe várias chaves na fila (uma por linha ou coladas pelo leitor)."""
    r = fila.adicionar(c, o.get('texto'))
    r['fila'] = fila.estado(c)
    fila.acordar()
    return r


@post('/api/fila/remover')
def _remover(c, o):
    """Tira uma chave da fila."""
    fila.remover(c, o.get('chave'))
    return fila.estado(c)


@post('/api/fila/limpar')
def _limpar(c, o):
    """Tira da lista as notas já lançadas."""
    fila.limpar_lancadas(c)
    return fila.estado(c)


@post('/api/fila/tentar-agora')
def _tentar_agora(c, o):
    """Pede nova tentativa para uma chave (continua valendo o limite)."""
    fila.tentar_agora(c, o.get('chave'))
    fila.acordar()
    return fila.estado(c)
