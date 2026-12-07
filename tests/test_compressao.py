import gzip

import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


GZ = {"Accept-Encoding": "gzip, deflate, br"}


def test_paginas_e_arquivos_de_texto_vao_compactados(app):
    c = app.test_client()
    for url in ["/explorar", "/static/style.css"]:
        r = c.get(url, headers=GZ)
        assert r.headers["Content-Encoding"] == "gzip" and "Accept-Encoding" in r.headers["Vary"]
        assert len(gzip.decompress(r.data)) > len(r.data)
    # sem gzip no pedido, vai normal
    assert "Content-Encoding" not in c.get("/static/style.css").headers


def test_arquivo_compactado_continua_respondendo_304(app):
    c = app.test_client()
    r = c.get("/static/style.css", headers=GZ)
    etag = r.headers["ETag"]
    assert etag.endswith('-gz"')
    de_novo = c.get("/static/style.css", headers={**GZ, "If-None-Match": etag})
    assert de_novo.status_code == 304 and not de_novo.data
    assert de_novo.headers["ETag"] == etag


def test_imagem_nao_e_recompactada(app):
    r = app.test_client().get("/static/icones/icone-192.png", headers=GZ)
    assert r.status_code == 200 and "Content-Encoding" not in r.headers
