"""Enquetes agendadas do Início, com horário local de Campina Grande no painel."""
import json
from datetime import datetime, timedelta, timezone

from .db import get_db

FUSO_CG = timezone(timedelta(hours=-3))
OPCOES_PRESENCA = ("Tô confirmado(a) no PP!", "Vou se arrumar companhia", "Hoje fico só na resenha")


def agora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def horario_utc(valor):
    local = datetime.strptime(valor, "%Y-%m-%dT%H:%M").replace(tzinfo=FUSO_CG)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def horario_local(valor):
    utc = datetime.strptime(valor, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return utc.astimezone(FUSO_CG).strftime("%Y-%m-%dT%H:%M")


def ativa():
    momento = agora()
    return get_db().execute(
        """SELECT * FROM enquetes_inicio WHERE publicada = 1 AND inicio <= ? AND fim > ?
           ORDER BY inicio DESC, id DESC LIMIT 1""", (momento, momento)).fetchone()


def chave(enquete):
    return f"inicio-{enquete['id']}"


def opcoes(enquete):
    return OPCOES_PRESENCA if enquete["tipo"] == "presenca" else json.loads(enquete["opcoes"])


def participantes(enquete):
    if not enquete or enquete["tipo"] != "presenca":
        return set()
    return {v["user_id"] for v in get_db().execute(
        "SELECT user_id FROM votos WHERE enquete_id = ? AND opcao = 0", (chave(enquete),))}
