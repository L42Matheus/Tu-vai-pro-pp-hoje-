"""Proteção contra golpes nas conversas.

- Alerta (não bloqueia): mensagens que falam de dinheiro, Pix, empréstimo ou venda de
  ingresso/camarote/abadá. Quem recebe vê um aviso embaixo da mensagem.
- Bloqueio: links, telefones e "me chama no zap/insta" nas conversas privadas até os dois
  trocarem algumas mensagens. Trava o golpe de levar a pessoa pra fora do app logo de cara.
"""
from __future__ import annotations

import re

MENSAGENS_PARA_LIBERAR_CONTATO = 10

_DINHEIRO = re.compile(
    r"\b(pix|chave\s+pix|transfer[eêi]\w*|empr[eé]st\w*|me\s+empresta|dinheiro|grana|dep[oó]sit\w*|boleto|"
    r"cart[aã]o\s+de\s+cr[eé]dito|conta\s+banc[aá]ria|ingressos?|camarotes?|abad[aá]s?|"
    r"r\$\s?\d+|\d+\s?reais|paga\s+pra\s+mim|me\s+ajuda\s+com\s+\d+)\b",
    re.IGNORECASE)

_CONTATO = re.compile(
    r"(https?://|www\.|\bwa\.me\b|\b[\w-]+\.(com|net|org|br|me|ly|io|app|link)\b|"
    r"\b(whats\s?app|whats|wpp|zap|zapzap|telegram|insta|instagram|tiktok|face|facebook)\b|"
    r"(^|\s)@\w{3,}|"
    r"(\+?55[\s.-]?)?\(?\d{2}\)?[\s.-]?9?\s?\d{4}[\s.-]?\d{4})",
    re.IGNORECASE)


def fala_de_dinheiro(texto: str) -> bool:
    return bool(_DINHEIRO.search(texto or ""))


def tem_contato_externo(texto: str) -> bool:
    return bool(_CONTATO.search(texto or ""))


def alerta_de(texto: str):
    """Valor guardado junto da mensagem para mostrar o aviso a quem recebe."""
    return "dinheiro" if fala_de_dinheiro(texto) else None


AVISO_DINHEIRO = "Cuidado: nunca mande dinheiro, Pix ou compre ingresso de quem conheceu aqui."
AVISO_CONTATO = (f"Links, telefone e redes sociais só depois de {MENSAGENS_PARA_LIBERAR_CONTATO} mensagens "
                 "trocadas. É pra segurança de todo mundo 😉")
