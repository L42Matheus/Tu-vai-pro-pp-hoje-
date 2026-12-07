"""Miniaturas e cabeçalhos de cache das fotos.

O feed mostra uma miniatura leve (WebP, ~40-80 KB); a foto inteira (JPEG até 1280x1600) só
abre na página do post. Fotos de post nunca mudam depois de publicadas, então o navegador
pode guardar: isso corta a maior parte do tráfego de saída (que é cobrado por GB).
"""
from __future__ import annotations

import hashlib
from io import BytesIO

from flask import Response, request
from PIL import Image

LADO_MINI = (720, 900)   # nítida em celular 2x na largura do cartão
GUARDAR_SEGUNDOS = 86400  # 1 dia; depois revalida pelo ETag (resposta 304, sem baixar de novo)


def miniatura(jpeg: bytes) -> bytes:
    with Image.open(BytesIO(jpeg)) as imagem:
        imagem = imagem.convert("RGB")
        imagem.thumbnail(LADO_MINI)
        saida = BytesIO()
        imagem.save(saida, format="WEBP", quality=72, method=4)
        return saida.getvalue()


def resposta_foto(dados: bytes, mimetype: str) -> Response:
    """Foto privada (depende de quem vê) que o navegador pode guardar e revalidar."""
    etag = hashlib.sha1(dados).hexdigest()[:20]
    cabecalhos = {"Cache-Control": f"private, max-age={GUARDAR_SEGUNDOS}", "ETag": f'"{etag}"',
                  "X-Content-Type-Options": "nosniff", "Vary": "Cookie"}
    if request.if_none_match.contains(etag):
        return Response(status=304, headers=cabecalhos)
    return Response(dados, mimetype=mimetype, headers=cabecalhos)
