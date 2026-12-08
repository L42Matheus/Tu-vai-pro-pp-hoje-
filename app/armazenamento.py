"""Fotos no bucket (armazenamento de objetos S3, no Railway: Storage Bucket).

Por que: guardar foto dentro do Postgres deixa o banco pesado (e caro) e faz toda foto
sair pelo app, que paga tráfego por GB. No bucket, o app só confere se a pessoa pode ver
e manda o celular buscar a foto direto lá, por um link temporário assinado (o bucket não
cobra tráfego de saída).

Liga sozinho quando as variáveis S3_* existem; sem elas, tudo continua no banco como antes.
Se o bucket falhar ao guardar, a foto fica no banco: ninguém perde post.
"""
from __future__ import annotations

import time

from flask import current_app

VALIDADE_LINK = 7 * 24 * 3600   # máximo do link assinado
REUSAR_LINK_ATE = 24 * 3600     # reusa o mesmo link enquanto faltar mais que isso (o navegador guarda a foto)
GUARDAR_NO_NAVEGADOR = "private, max-age=86400"


class BucketS3:
    def __init__(self, endpoint, bucket, regiao, chave_id, segredo, estilo="virtual-host"):
        import boto3
        from botocore.config import Config
        self.bucket = bucket
        self.cliente = boto3.client(
            "s3", endpoint_url=endpoint, region_name=regiao or "auto",
            aws_access_key_id=chave_id, aws_secret_access_key=segredo,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3},
                          s3={"addressing_style": "path" if estilo == "path" else "virtual"}))

    def guardar(self, chave: str, dados: bytes, tipo: str) -> None:
        self.cliente.put_object(Bucket=self.bucket, Key=chave, Body=dados, ContentType=tipo,
                                CacheControl=GUARDAR_NO_NAVEGADOR)

    def link(self, chave: str, segundos: int) -> str:
        return self.cliente.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": chave}, ExpiresIn=segundos)

    def apagar(self, chaves: list[str]) -> None:
        for i in range(0, len(chaves), 1000):
            self.cliente.delete_objects(Bucket=self.bucket,
                                        Delete={"Objects": [{"Key": c} for c in chaves[i:i + 1000]], "Quiet": True})


    def apagar_prefixo(self, prefixo: str) -> int:
        total = 0
        for pagina in self.cliente.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefixo):
            chaves = [o["Key"] for o in pagina.get("Contents", [])]
            if chaves:
                self.apagar(chaves)
                total += len(chaves)
        return total


class BucketNaMemoria:
    """Bucket de mentira pros testes."""
    def __init__(self, falhar=False):
        self.objetos: dict[str, tuple[bytes, str]] = {}
        self.falhar = falhar

    def guardar(self, chave, dados, tipo):
        if self.falhar:
            raise OSError("bucket fora do ar")
        self.objetos[chave] = (dados, tipo)

    def link(self, chave, segundos):
        return f"https://bucket.teste/{chave}?expira={segundos}"

    def apagar(self, chaves):
        for c in chaves:
            self.objetos.pop(c, None)

    def apagar_prefixo(self, prefixo):
        chaves = [c for c in self.objetos if c.startswith(prefixo)]
        self.apagar(chaves)
        return len(chaves)


def criar(config) -> BucketS3 | None:
    if not (config.get("S3_BUCKET") and config.get("S3_ENDPOINT") and config.get("S3_ACCESS_KEY_ID")):
        return None
    return BucketS3(config["S3_ENDPOINT"], config["S3_BUCKET"], config.get("S3_REGION"),
                    config["S3_ACCESS_KEY_ID"], config["S3_SECRET_ACCESS_KEY"], config.get("S3_URL_STYLE"))


def bucket():
    return current_app.extensions.get("armazenamento")


def guardar(arquivos: dict[str, tuple[bytes, str]]) -> bool:
    """Guarda {chave: (dados, tipo)} no bucket. Devolve False (e loga) se não deu ou se não há bucket."""
    b = bucket()
    if b is None:
        return False
    try:
        for chave, (dados, tipo) in arquivos.items():
            b.guardar(chave, bytes(dados), tipo)
        return True
    except Exception as erro:  # noqa: BLE001 - qualquer falha do bucket cai no plano B (banco)
        current_app.logger.warning("Bucket indisponível ao guardar %s: %s", list(arquivos), erro)
        return False


_links: dict[str, tuple[str, float]] = {}


def link(chave: str) -> str:
    """Link assinado pra foto. Reusa o mesmo por um tempo pra o navegador aproveitar o que já baixou."""
    agora = time.time()
    guardado = _links.get(chave)
    if guardado and guardado[1] - agora > REUSAR_LINK_ATE:
        return guardado[0]
    url = bucket().link(chave, VALIDADE_LINK)
    _links[chave] = (url, agora + VALIDADE_LINK)
    if len(_links) > 20000:
        _links.clear()
    return url


def apagar(chaves: list[str]) -> None:
    """Apaga do bucket (foto de post apagado é dado pessoal). Falha só vai pro log."""
    chaves = [c for c in chaves if c]
    b = bucket()
    if not chaves or b is None:
        return
    for c in chaves:
        _links.pop(c, None)
    try:
        b.apagar(chaves)
    except Exception as erro:  # noqa: BLE001
        current_app.logger.warning("Não deu pra apagar do bucket %s: %s", chaves, erro)


# ---------------------------------------------------------------- chaves das fotos
def chaves_post(prefixo: str | None) -> list[str]:
    return [f"{prefixo}/foto.jpg", f"{prefixo}/mini.webp"] if prefixo else []
