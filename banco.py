"""Banco de dados (SQLite), configuração e backup automático."""
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from classificador import AREAS, PENDENTE, classificar, classificar_sub, nome_norm

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'dados'
DB = DATA / 'gastos.sqlite3'
BACKUPS = DATA / 'backups'
NOTAS = DATA / 'notas'            # cópia de cada XML recebido, organizada por mês
COMPROVANTES = DATA / 'comprovantes'  # cópia de cada foto/PDF anexado
CONFIG = DATA / 'config.json'
VERSAO_BANCO = 9

# Tipos de documento fiscal que pedem atenção do usuário.
NOTA_MANUAL = 'nota completa de lançamento manual'
SEM_COBRANCA = 'sem cobrança (bonificação/remessa)'
POSSIVEL_DUPLICATA = 'possível lançamento repetido'

PADRAO = {
    'empresa': 'MINHA EMPRESA LTDA',
    'cnpj': '11222333000181',
    'uf_codigo': '41',
    'certificado_impressao_digital': '0000000000000000000000000000000000000000',
    'porta': 8765,
    'backups_guardados': 30,
}


def carregar_config():
    DATA.mkdir(exist_ok=True)
    cfg = dict(PADRAO)
    if CONFIG.exists():
        try:
            cfg.update(json.loads(CONFIG.read_text(encoding='utf-8-sig')))
        except ValueError as e:
            raise SystemExit(f'O arquivo {CONFIG} está com erro de digitação: {e}')
    else:
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    cfg['cnpj'] = re.sub(r'[^0-9A-Za-z]', '', str(cfg['cnpj'])).upper()
    cfg['porta'] = int(cfg['porta'])
    return cfg


CFG = carregar_config()


def conectar():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c


@contextmanager
def transacao():
    c = conectar()
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


ESQUEMA = f'''
CREATE TABLE IF NOT EXISTS pessoal(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL CHECK(tipo IN ('funcionarios','extras')),
    dia TEXT NOT NULL,
    nome TEXT NOT NULL CHECK(length(trim(nome))>0),
    funcao TEXT NOT NULL DEFAULT '',
    valor INTEGER NOT NULL CHECK(valor>0),
    CHECK((tipo='funcionarios' AND length(trim(funcao))>0) OR (tipo='extras' AND funcao='')));
CREATE INDEX IF NOT EXISTS ix_pessoal_dia ON pessoal(dia,tipo);
CREATE TABLE IF NOT EXISTS cadastro_pessoal(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL CHECK(tipo IN ('funcionarios','extras')),
    nome TEXT NOT NULL CHECK(length(trim(nome))>0),
    funcao TEXT NOT NULL DEFAULT '',
    valor INTEGER NOT NULL CHECK(valor>0));
CREATE TABLE IF NOT EXISTS preferencias(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS regras_area(termo TEXT PRIMARY KEY, area TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS regras_sub(termo TEXT PRIMARY KEY, area TEXT NOT NULL, sub TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS suppliers(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, doc TEXT, kind TEXT NOT NULL, UNIQUE(name, doc));
CREATE TABLE IF NOT EXISTS products(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL,
    area TEXT NOT NULL DEFAULT '{PENDENTE}', origem TEXT NOT NULL DEFAULT 'pendente',
    sub TEXT NOT NULL DEFAULT '', sub_origem TEXT NOT NULL DEFAULT '',
    UNIQUE(name, unit));
CREATE TABLE IF NOT EXISTS purchases(
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, ref TEXT UNIQUE, day TEXT NOT NULL,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id), total INTEGER NOT NULL,
    paid INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active', notes TEXT DEFAULT '',
    xml BLOB);
CREATE TABLE IF NOT EXISTS items(
    id INTEGER PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases(id),
    product_id INTEGER NOT NULL REFERENCES products(id), description TEXT NOT NULL,
    code TEXT DEFAULT '', barcode TEXT DEFAULT '', ncm TEXT DEFAULT '', cfop TEXT DEFAULT '',
    unit TEXT NOT NULL, qty TEXT NOT NULL, price TEXT NOT NULL, total INTEGER NOT NULL,
    sem_custo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS preco_tributacao(
    item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    unidade TEXT NOT NULL, fator TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS preco_regras(
    fornecedor INTEGER NOT NULL REFERENCES suppliers(id), codigo TEXT NOT NULL,
    descricao TEXT NOT NULL, unidade TEXT NOT NULL, nome TEXT NOT NULL,
    base TEXT NOT NULL, fator TEXT NOT NULL, tamanho TEXT NOT NULL,
    PRIMARY KEY(fornecedor,codigo,descricao,unidade));
CREATE TABLE IF NOT EXISTS item_area(
    item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE, area TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS aliases(
    supplier_id INTEGER REFERENCES suppliers(id), code TEXT, description TEXT, unit TEXT,
    product_id INTEGER REFERENCES products(id), PRIMARY KEY(supplier_id, code, description, unit));
CREATE TABLE IF NOT EXISTS product_names(
    norm TEXT, unit TEXT, product_id INTEGER REFERENCES products(id),
    PRIMARY KEY(norm, unit, product_id));
CREATE TABLE IF NOT EXISTS documents(
    hash TEXT PRIMARY KEY, ref TEXT, kind TEXT, xml BLOB, day TEXT, supplier TEXT, total INTEGER,
    reviewed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS canceled(ref TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS anexos(
    id INTEGER PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases(id),
    nome TEXT NOT NULL, tipo TEXT NOT NULL, tamanho INTEGER NOT NULL, dados BLOB NOT NULL,
    criado TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_anexos_compra ON anexos(purchase_id);
CREATE TABLE IF NOT EXISTS ajustes(
    id INTEGER PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases(id),
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE, qtd TEXT NOT NULL DEFAULT '0',
    valor INTEGER NOT NULL, motivo TEXT NOT NULL, dia TEXT NOT NULL, criado TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_purchase_day ON purchases(day);
CREATE INDEX IF NOT EXISTS ix_items_product ON items(product_id);
CREATE INDEX IF NOT EXISTS ix_items_purchase ON items(purchase_id);
CREATE INDEX IF NOT EXISTS ix_items_barcode ON items(barcode, unit);
CREATE INDEX IF NOT EXISTS ix_documents_ref ON documents(ref);
'''

# Conversão dos centros de custo/categorias da versão 0.3 para as novas áreas.
CENTRO_ANTIGO = {
    'Cozinha': 'Cozinha', 'Churrasqueira': 'Churrasqueira', 'Bar e bebidas': 'Bebidas',
    'Cafeteria': 'Balcão', 'Salão': 'Balcão', 'Eventos': 'Cozinha', 'Higienização': 'Limpeza',
    'Manutenção': 'Manutenções', 'Administrativo': 'Gastos fixos', 'Funcionários': 'Gastos fixos',
    'Infraestrutura': 'Gastos fixos',
}
CATEGORIA_ANTIGA = {
    'Limpeza': 'Limpeza', 'Manutenção': 'Manutenções', 'Energia e água': 'Gastos fixos',
    'Pessoal': 'Gastos fixos', 'Serviços': 'Gastos fixos', 'Impostos e taxas': 'Gastos fixos',
    'Bebidas': 'Bebidas',
}


def _colunas(c, tabela):
    return {r[1] for r in c.execute(f'PRAGMA table_info({tabela})')}


def preparar():
    DATA.mkdir(exist_ok=True)
    c = conectar()
    try:
        c.execute('PRAGMA journal_mode=WAL')
        antes = _colunas(c, 'products')
        c.executescript(ESQUEMA)
        if 'area' not in _colunas(c, 'products'):
            c.execute(f"ALTER TABLE products ADD COLUMN area TEXT NOT NULL DEFAULT '{PENDENTE}'")
            c.execute("ALTER TABLE products ADD COLUMN origem TEXT NOT NULL DEFAULT 'pendente'")
        if 'sem_custo' not in _colunas(c, 'items'):
            c.execute('ALTER TABLE items ADD COLUMN sem_custo INTEGER NOT NULL DEFAULT 0')
        if 'reviewed' not in _colunas(c, 'documents'):
            c.execute('ALTER TABLE documents ADD COLUMN reviewed INTEGER NOT NULL DEFAULT 0')
        if 'recebido' not in _colunas(c, 'documents'):
            c.execute('ALTER TABLE documents ADD COLUMN recebido TEXT')
        if 'compra_id' not in _colunas(c, 'documents'):
            c.execute('ALTER TABLE documents ADD COLUMN compra_id INTEGER')
        versao = c.execute('PRAGMA user_version').fetchone()[0]
        if versao < 2:
            _migrar_v2(c, antes)
        if versao < 3:
            for d in c.execute('SELECT hash, ref, kind, day, xml FROM documents').fetchall():
                guardar_nota_arquivo(d['day'], d['ref'], d['kind'], d['xml'], d['hash'])
        if versao < 5:
            _migrar_v5(c)
        if versao < 7:
            _migrar_v7(c)
        if versao < 8:
            _migrar_v8(c)
        if versao < 9:
            _migrar_v9(c)
        c.execute(f'PRAGMA user_version={VERSAO_BANCO}')
        c.commit()
    finally:
        c.close()


def _migrar_v2(c, colunas_antigas):
    """Versão 0.3 -> 0.4: centros de custo e categorias viram uma única ÁREA."""
    if 'center' in colunas_antigas:
        for pr in c.execute('SELECT * FROM products').fetchall():
            antiga = CENTRO_ANTIGO.get(pr['center']) or CATEGORIA_ANTIGA.get(pr['category'])
            if pr['classification'] == 'manual' and antiga:
                area, origem = antiga, 'manual'
            else:
                ncms = [r[0] for r in c.execute(
                    "SELECT DISTINCT ncm FROM items WHERE product_id=? AND ncm<>''", (pr['id'],))]
                area, origem = classificar(pr['name'], ncms[0] if len(ncms) == 1 else '')
                if area == PENDENTE and antiga:
                    area, origem = antiga, 'nome'
            c.execute('UPDATE products SET area=?, origem=? WHERE id=?', (area, origem, pr['id']))
    tabelas = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'allocations' in tabelas:
        for a in c.execute('SELECT item_id, center1 FROM allocations').fetchall():
            area = CENTRO_ANTIGO.get(a['center1'])
            if area:
                c.execute('INSERT OR REPLACE INTO item_area VALUES(?, ?)', (a['item_id'], area))
    c.execute("UPDATE documents SET kind=? WHERE kind='revisar compra manual vinculada'", (NOTA_MANUAL,))
    c.executemany('INSERT OR IGNORE INTO product_names VALUES(?, ?, ?)',
                  [(nome_norm(r['name']), r['unit'], r['id'])
                   for r in c.execute('SELECT id, name, unit FROM products')])


def _migrar_v5(c):
    """Recupera a relação qTrib/qCom de XMLs anteriores, sem alterar lançamentos."""
    from fiscal import ler_xml, guardar_conversao, _t, ET
    for compra in c.execute("SELECT id,xml FROM purchases WHERE source='NF-e' AND xml IS NOT NULL"):
        try:
            produtos = ler_xml(compra['xml']).findall('.//infNFe/det/prod')
        except (ET.ParseError, ValueError, LookupError):
            continue
        itens = c.execute('SELECT id,description,code,unit FROM items WHERE purchase_id=? ORDER BY id',
                          (compra['id'],)).fetchall()
        if len(itens) != len(produtos):
            continue
        for item, p in zip(itens, produtos):
            if (item['description'], item['code'], item['unit']) == (
                    _t(p,'xProd'), _t(p,'cProd'), _t(p,'uCom').upper() or 'UN'):
                guardar_conversao(c, item['id'], p)


def _migrar_v7(c):
    """Cadastro fixo de funcionários e extras, criado a partir do que já foi lançado."""
    if c.execute('SELECT 1 FROM cadastro_pessoal').fetchone():
        return
    ultimo = c.execute("SELECT MAX(substr(dia,1,7)) FROM pessoal WHERE tipo='funcionarios'").fetchone()[0]
    if ultimo:
        c.execute('''INSERT INTO cadastro_pessoal(tipo,nome,funcao,valor)
                     SELECT tipo,nome,funcao,valor FROM pessoal
                     WHERE tipo='funcionarios' AND substr(dia,1,7)=? ORDER BY nome COLLATE NOCASE, id''',
                  (ultimo,))
    vistos = set()
    for r in c.execute("SELECT nome,valor FROM pessoal WHERE tipo='extras' ORDER BY dia DESC, id DESC").fetchall():
        if r['nome'].casefold() not in vistos:
            vistos.add(r['nome'].casefold())
            c.execute("INSERT INTO cadastro_pessoal(tipo,nome,funcao,valor) VALUES('extras',?,'',?)",
                      (r['nome'], r['valor']))


def _migrar_v8(c):
    """Nova área Bebidas: refaz a sugestão dos itens que o programa classificou sozinho.
    Itens que você mesmo definiu (origem 'manual') não mudam."""
    for pr in c.execute("SELECT id,name FROM products WHERE origem IN ('nome','ncm','pendente')").fetchall():
        ncms = [r[0] for r in c.execute("SELECT DISTINCT ncm FROM items WHERE product_id=? AND ncm<>''", (pr['id'],))]
        area, origem = classificar(pr['name'], ncms[0] if len(ncms) == 1 else '')
        c.execute('UPDATE products SET area=?, origem=? WHERE id=?', (area, origem, pr['id']))


def _migrar_v9(c):
    """Subgrupos: acrescenta as colunas e sugere o subgrupo dos itens que já existem."""
    colunas = {r[1] for r in c.execute('PRAGMA table_info(products)')}
    if 'sub' not in colunas:
        c.execute("ALTER TABLE products ADD COLUMN sub TEXT NOT NULL DEFAULT ''")
        c.execute("ALTER TABLE products ADD COLUMN sub_origem TEXT NOT NULL DEFAULT ''")
    for pr in c.execute('SELECT id, name, area FROM products').fetchall():
        sub, origem = classificar_sub(pr['name'], pr['area'])
        if sub:
            c.execute('UPDATE products SET sub=?, sub_origem=? WHERE id=?', (sub, origem, pr['id']))


def desbloquear(arquivo):
    """Tira a marca de 'arquivo baixado da internet' (Zone.Identifier) de um arquivo do próprio programa.
    Sem isso o Windows recusa os .ps1 ('não está assinado digitalmente') depois de extrair um zip baixado.
    Não altera nenhuma política de segurança do Windows."""
    if os.name != 'nt':
        return
    try:
        os.remove(f'{arquivo}:Zone.Identifier')
    except OSError:
        pass  # já estava liberado


def desbloquear_scripts():
    for f in ROOT.glob('*.ps1'):
        desbloquear(f)


def inicio_mes(c):
    """Dia em que o mês da empresa começa (1 a 28). Padrão: dia 1."""
    r = c.execute("SELECT valor FROM preferencias WHERE chave='inicio_mes'").fetchone()
    return int(r[0]) if r else 1


def definir_inicio_mes(c, dia):
    try:
        dia = int(dia)
    except (TypeError, ValueError):
        dia = 0
    if not 1 <= dia <= 28:
        raise ValueError('Escolha um dia entre 1 e 28.')
    c.execute("INSERT OR REPLACE INTO preferencias VALUES('inicio_mes',?)", (str(dia),))
    return dia


# ---------------------------------------------------------------- arquivos
def _seguro(texto, limite=60):
    return re.sub(r'[^A-Za-z0-9._-]+', '-', nome_norm(texto).replace(' ', '-'))[:limite].strip('-') or 'arquivo'


def _gravar(pasta, nome, dados):
    pasta.mkdir(parents=True, exist_ok=True)
    alvo = pasta / nome
    if alvo.exists():
        if alvo.read_bytes() == dados:
            return alvo
        alvo = pasta / f'{alvo.stem}-{datetime.now():%H%M%S%f}{alvo.suffix}'
    tmp = alvo.with_name(alvo.name + '.tmp')
    tmp.write_bytes(dados)
    tmp.replace(alvo)
    return alvo


def guardar_nota_arquivo(dia, ref, tipo, xml, digest):
    """Cópia do XML em dados/notas/AAAA-MM/, além da cópia dentro do banco."""
    if not xml:
        return None
    dia = (dia or '')[:10] or 'sem-data'
    nome = f'{dia}_{_seguro(ref or digest[:16], 50)}_{_seguro(tipo, 30)}.xml'
    return _gravar(NOTAS / (dia[:7] if dia != 'sem-data' else dia), nome, bytes(xml))


def guardar_comprovante_arquivo(compra_id, nome, dados):
    base, _, ext = nome.rpartition('.')
    final = f'compra-{compra_id}_{_seguro(base or nome, 40)}.{_seguro(ext, 5) if base else "bin"}'
    return _gravar(COMPROVANTES / datetime.now().strftime('%Y-%m'), final, dados)


# ---------------------------------------------------------------- backup
_trava_backup = threading.Lock()


def fazer_backup(agora_mesmo=False):
    """Cópia segura do banco em dados/backups. Uma por dia, ou extra quando pedida."""
    with _trava_backup:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        agora = datetime.now()
        nome = f'gastos-{agora:%Y-%m-%d-%H%M%S}' if agora_mesmo else f'gastos-{agora:%Y-%m-%d}'
        alvo = BACKUPS / f'{nome}.sqlite3'
        if alvo.exists() and not agora_mesmo:
            return alvo
        tmp = alvo.with_name(alvo.name + '.tmp')
        origem, destino = conectar(), sqlite3.connect(tmp)
        try:
            origem.backup(destino)
        finally:
            destino.close()
            origem.close()
        tmp.replace(alvo)
        guardar = max(3, int(CFG.get('backups_guardados', 30)))
        copias = sorted(BACKUPS.glob('gastos-*.sqlite3'), key=lambda p: p.stat().st_mtime)
        for velho in copias[:-guardar]:
            velho.unlink(missing_ok=True)
        return alvo


def ultimo_backup():
    copias = sorted(BACKUPS.glob('gastos-*.sqlite3'), key=lambda p: p.stat().st_mtime)
    if not copias:
        return None
    return datetime.fromtimestamp(copias[-1].stat().st_mtime).strftime('%Y-%m-%d %H:%M')


def areas_validas():
    return AREAS + [PENDENTE]
