"""Cópias de segurança na tela: avisos (rodapé e Início), lista de backups e restauração."""
from moinho.boletos import enviar
from moinho.fiscal import fila
from moinho.nucleo import backup, banco
from moinho.nucleo.banco import gravar_preferencia, ler_preferencia, transacao
from moinho.nucleo.registro import registrar
from moinho.rotas import especial, get, post

ESPERA_FILA = 10        # segundos esperando a consulta à SEFAZ terminar
ESPERA_PLANILHA = 60    # segundos esperando a gravação na planilha terminar
OCUPADO = 'Há {} em andamento. Aguarde um minuto e tente de novo; nada foi mudado.'


def avisos(c):
    """Avisos das cópias; ``sem_extra`` aparece até a pessoa dizer que viu (uma vez só)."""
    sem_extra = (not ler_preferencia(c, 'backup_pasta_extra', '').strip()
                 and ler_preferencia(c, 'aviso_copia_extra_visto', '') != '1')
    return {'ultimo': backup.ultimo_backup(), 'avisos': backup.avisos(),
            'planilha_em_espera': banco.planilha_em_espera(), 'sem_extra': sem_extra}


def aviso_visto(c, o):  # pylint: disable=unused-argument
    """A pessoa leu que todas as cópias estão neste computador: não avisar de novo."""
    gravar_preferencia(c, 'aviso_copia_extra_visto', '1')
    return {'ok': True}


def _trocar_banco(alvo):
    """Guarda o estado atual, restaura ``alvo`` e, se algo der errado, volta ao que era."""
    antes = backup.guardar_antes_de_restaurar()
    backup.cancelar_agendado()
    ja_esperava = banco.planilha_em_espera()
    banco.segurar_planilha()        # antes de trocar: ninguém regrava a planilha com dados velhos
    try:
        banco.restaurar_copia(alvo)
        banco.preparar()            # cópia de versão antiga é atualizada
        with transacao() as c:
            banco.acertar_depois_de_restaurar(c)
    except Exception as e:
        registrar(f'Falha ao restaurar {alvo.name}', e)
        banco.restaurar_copia(antes)
        if not ja_esperava:
            banco.liberar_planilha()
        raise ValueError(f'Não foi possível restaurar esta cópia: {e}. Os dados continuam como estavam.') from e
    return antes


def restaurar(o):
    """Restaura um backup da lista. A fila da SEFAZ e a gravação na planilha ficam paradas enquanto troca."""
    alvo = backup.caminho_listado(o.get('nome'))
    defeito = banco.defeito_da_copia(alvo)
    if defeito:
        raise ValueError(f'Não dá para restaurar: {defeito}.')
    if not fila._TRAVA_PASSO.acquire(timeout=ESPERA_FILA):  # pylint: disable=protected-access,consider-using-with
        raise ValueError(OCUPADO.format('uma consulta à SEFAZ'))
    try:
        if not enviar.TRAVA_LACO.acquire(timeout=ESPERA_PLANILHA):  # pylint: disable=consider-using-with
            raise ValueError(OCUPADO.format('uma gravação na planilha'))
        try:
            antes = _trocar_banco(alvo)
        finally:
            enviar.TRAVA_LACO.release()
    finally:
        fila._TRAVA_PASSO.release()  # pylint: disable=protected-access
    return {'ok': True, 'antes': antes.name, 'planilha_em_espera': banco.planilha_em_espera()}


def liberar_planilha(o):  # pylint: disable=unused-argument
    """A pessoa conferiu a planilha: volta a gravar nela."""
    banco.liberar_planilha()
    enviar.acordar()
    return {'ok': True}


# ---------------------------------------------------------------- rotas
get('/api/backup/situacao')(lambda c, q: avisos(c))
get('/api/backups')(lambda c, q: {'copias': backup.listar()})
post('/api/backup/aviso-visto')(aviso_visto)
especial('/api/backup/restaurar')(restaurar)
especial('/api/backup/liberar-planilha')(liberar_planilha)
