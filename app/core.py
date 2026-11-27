"""Regras de negócio puras do Tu vai pro PP hoje? (sem Flask, fáceis de testar)."""
from __future__ import annotations

from typing import Iterable, Optional

# Conquistas do contador "Meu São João" (dias de presença -> título)
CONQUISTAS = [
    (1, "Estreante do PP"),
    (5, "Pegando o ritmo"),
    (10, "Forrozeiro oficial"),
    (15, "Patrimônio do PP"),
    (20, "Forrozeiro raiz"),
    (25, "Só falta morar no PP"),
]
LENDA = "Lenda do PP"

# Recompensas patrocinadas por marco de presença (o último marco é a temporada completa)
RECOMPENSAS = [
    (5, "Desconto em loja de roupas"),
    (10, "Cupom gastronômico"),
    (15, "Benefício em estabelecimento parceiro"),
    (20, "Experiência promocional"),
    (None, "Certificado digital de Lenda do PP"),
]


def titulo(presencas: int, total: int) -> Optional[str]:
    """Título conquistado para um número de presenças."""
    if total > 0 and presencas >= total:
        return LENDA
    atual = None
    for limite, nome in CONQUISTAS:
        if presencas >= limite:
            atual = nome
    return atual


def tabela_conquistas(presencas: int, total: int) -> list[dict]:
    linhas = [
        {"rotulo": f"{limite} dia" + ("s" if limite > 1 else ""), "nome": nome,
         "liberada": presencas >= limite}
        for limite, nome in CONQUISTAS if limite < total
    ]
    linhas.append({"rotulo": "Temporada completa", "nome": LENDA,
                   "liberada": total > 0 and presencas >= total})
    return linhas


def proxima_conquista(presencas: int, total: int) -> Optional[dict]:
    for linha_limite, nome in [(l, n) for l, n in CONQUISTAS if l < total] + [(total, LENDA)]:
        if presencas < linha_limite:
            return {"nome": nome, "faltam": linha_limite - presencas}
    return None


def recompensas(presencas: int, total: int) -> list[dict]:
    lista = []
    for marco, descricao in RECOMPENSAS:
        alvo = total if marco is None else marco
        if alvo > total:
            continue
        lista.append({"marco": f"{alvo}/{total}", "descricao": descricao,
                      "liberada": presencas >= alvo})
    return lista


def interesses_em_comum(meus: Iterable[str], dele: Iterable[str]) -> list[str]:
    dele_set = set(dele)
    return [i for i in meus if i in dele_set]


def compatibilidade(meus: list[str], dele: list[str]) -> int:
    """Percentual simples: quanto dos meus interesses a outra pessoa também tem."""
    if not meus:
        return 0
    return round(100 * len(interesses_em_comum(meus, dele)) / len(meus))


def pontos_passaporte(missoes: list[dict], feitas: Iterable[str]) -> int:
    feitas_set = set(feitas)
    return sum(m["pontos"] for m in missoes if m["id"] in feitas_set)


def proxima_recompensa_passaporte(pontos: int, recompensas_pts: list[dict]) -> Optional[dict]:
    for r in sorted(recompensas_pts, key=lambda r: r["pontos"]):
        if pontos < r["pontos"]:
            return {**r, "faltam": r["pontos"] - pontos}
    return None


def montar_roteiro(orcamento: int, interesses: list[str], slots: list[dict],
                   inicio: float = 14) -> dict:
    """Monta um roteiro por horários respeitando o orçamento.

    Slots com menor `prioridade` são escolhidos primeiro (o Parque do Povo vem
    antes de tudo, para nunca faltar dinheiro para a festa). Em cada slot, vence
    a opção com mais interesses em comum; no empate, a mais barata.
    """
    restante = max(orcamento, 0)
    escolhidos = []
    interesses_set = set(interesses)
    for slot in sorted(slots, key=lambda s: s.get("prioridade", 10)):
        if slot["hora"] < inicio:
            continue
        opcoes = sorted(slot["opcoes"],
                        key=lambda o: (-len(interesses_set & set(o["tags"])), o["custo"]))
        for opcao in opcoes:
            if opcao["custo"] <= restante:
                escolhidos.append({**opcao, "hora": slot["hora"], "rotulo": slot["rotulo"]})
                restante -= opcao["custo"]
                break
    escolhidos.sort(key=lambda o: o["hora"])
    return {"itens": escolhidos, "usado": orcamento - restante if orcamento > 0 else 0,
            "saldo": restante}
