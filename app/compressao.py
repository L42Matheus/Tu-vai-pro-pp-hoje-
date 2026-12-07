"""Compacta (gzip) as respostas de texto: páginas, CSS, JavaScript, JSON e SVG.

Tráfego de saída é cobrado por GB; texto compactado fica uns 70% menor (o mapa do PP City
cai de ~415 KB pra ~115 KB). Imagens (JPEG/WebP) já vêm compactadas e ficam de fora.
Arquivos fixos (static e o mapa) têm ETag: a versão compactada fica guardada na memória.
"""
from __future__ import annotations

import gzip
from collections import OrderedDict

from flask import Flask, request

TIPOS = {"text/html", "text/css", "text/plain", "application/javascript", "text/javascript",
         "application/json", "image/svg+xml", "application/manifest+json"}
MINIMO = 1024        # menos que isso não compensa
GUARDADOS_MAX = 64   # arquivos fixos compactados guardados na memória
_guardados: OrderedDict[str, bytes] = OrderedDict()


def _compactar(corpo: bytes, chave: str | None) -> bytes:
    if chave and chave in _guardados:
        _guardados.move_to_end(chave)
        return _guardados[chave]
    pronto = gzip.compress(corpo, compresslevel=6)
    if chave:
        _guardados[chave] = pronto
        if len(_guardados) > GUARDADOS_MAX:
            _guardados.popitem(last=False)
    return pronto


SUFIXO = "-gz"


def ligar(app: Flask) -> None:
    @app.before_request
    def etag_sem_sufixo():
        # o navegador devolve o ETag da versão compactada; tira o sufixo pra o Flask reconhecer
        # e responder 304 (não mudou) em vez de mandar o arquivo de novo
        valor = request.environ.get("HTTP_IF_NONE_MATCH")
        if valor and SUFIXO in valor:
            request.environ["HTTP_IF_NONE_MATCH"] = valor.replace(SUFIXO + '"', '"')
            request.environ["ppz.etag_gz"] = True

    @app.after_request
    def compactar(resposta):
        resposta.vary.add("Accept-Encoding")
        if resposta.status_code == 304 and request.environ.get("ppz.etag_gz"):
            etag, fraco = resposta.get_etag()
            if etag and not etag.endswith(SUFIXO):
                resposta.set_etag(etag + SUFIXO, weak=fraco)
            return resposta
        if (resposta.status_code != 200 or resposta.mimetype not in TIPOS
                or "gzip" not in request.headers.get("Accept-Encoding", "")
                or "Content-Encoding" in resposta.headers
                or (resposta.is_streamed and not resposta.direct_passthrough)):
            return resposta
        etag, fraco = resposta.get_etag()
        resposta.direct_passthrough = False  # arquivo (send_file): lê o conteúdo pra compactar
        corpo = resposta.get_data()
        if len(corpo) < MINIMO:
            return resposta
        chave = f"{request.path}:{etag}" if etag else None
        pronto = _compactar(corpo, chave)
        resposta.set_data(pronto)
        resposta.headers["Content-Encoding"] = "gzip"
        if etag:  # o ETag muda junto com o conteúdo entregue
            resposta.set_etag(etag + SUFIXO, weak=fraco)
        return resposta
