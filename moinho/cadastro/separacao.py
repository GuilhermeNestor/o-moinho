"""Separação da descrição do item em produto, tipo, marca, características e tamanho.

CONTRATO (Fase 0). O agente de separação implementa estas funções sem mudar as assinaturas.

Exemplo: 'LEITE ITALAC 1L INTEGRAL C/TAMPA' (UN)
    produto='Leite', tipo='Integral', marca='Italac', caracteristicas=['Com tampa'],
    medida='ml', quantidade=Decimal('1000'), tamanho='1 L', embalagem=1, situacao='certo'

A Preços junta itens pelo par (produto, medida + quantidade): Leite 1 L e Leite 500 ml são grupos diferentes.
O que o usuário corrige (origem='usuario') nunca é sobrescrito pela análise automática.
"""
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class Analise:
    """Resultado da separação de uma descrição."""

    produto: str = ''                 # forma de exibição: 'Leite', 'Açúcar refinado', 'Leite condensado'
    tipo: str = ''                    # 'Integral', 'Desnatado' (não separa o grupo na Preços)
    marca: str = ''                   # 'Italac'
    caracteristicas: list = field(default_factory=list)   # ['Longa vida', 'Com tampa']
    medida: str = ''                  # 'ml' | 'g' | 'un' | '' (sem tamanho)
    quantidade: Decimal | None = None  # na medida: 1 L -> 1000 (ml); 1 kg -> 1000 (g)
    tamanho: str = ''                 # rótulo: '1 L', '500 g', '600 ml'
    embalagem: int = 1                # unidades na embalagem comprada (LT12 -> 12, CX6 -> 6)
    presumido: bool = False           # tamanho veio do padrão do produto (ex.: leite UHT = 1 L)
    situacao: str = 'conferir'        # 'certo' | 'conferir'
    motivo: str = ''                  # por que está para conferir (texto para o usuário)


def analisar(c, descricao, unidade='', ean='', fornecedor=''):
    """Separa a descrição usando o vocabulário padrão + o aprendido (tabela vocabulario). Não grava."""
    raise NotImplementedError


def gravar(c, product_id, ean='', fornecedor=''):
    """Analisa products.name/unit e grava em analise_item (não toca em linhas com origem='usuario')."""
    raise NotImplementedError


def corrigir(c, product_id, mudancas, aplicar_semelhantes=True):
    """Correção do usuário: grava com origem='usuario', registra em correcoes, aprende no vocabulario
    e reaplica nos outros itens automáticos. Devolve quantos itens mudaram."""
    raise NotImplementedError


def reanalisar_todos(c):
    """Reanalisa todos os products (usado na migração v10 e quando o vocabulário muda). Devolve o total."""
    return 0
