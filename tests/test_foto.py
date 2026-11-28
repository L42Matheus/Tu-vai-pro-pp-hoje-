import io
import os
import struct
import zlib

import pytest

from app import create_app


def png_minimo():
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"\x00\xff\x00\x00"
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def logado(app, email="lu@e.com"):
    c = app.test_client()
    c.post("/entrar/demo", data={"nome": "Lu", "email": email})
    return c


def enviar(c, dados, nome="foto.png", json=False):
    headers = {"Accept": "application/json"} if json else {}
    return c.post("/perfil/foto", data={"foto": (io.BytesIO(dados), nome)},
                  content_type="multipart/form-data", headers=headers)


def test_enviar_trocar_e_remover_foto(app):
    c = logado(app)
    r = enviar(c, png_minimo(), json=True)
    assert r.get_json()["ok"] is True
    url1 = r.get_json()["foto"]
    assert url1 in c.get("/perfil").get_data(as_text=True)
    servida = c.get(url1)
    assert servida.status_code == 200 and servida.mimetype == "image/png"
    assert servida.headers["X-Content-Type-Options"] == "nosniff"
    # trocar apaga a antiga do disco
    url2 = enviar(c, png_minimo(), json=True).get_json()["foto"]
    assert url2 != url1 and c.get(url1).status_code == 404
    # aparece pra quem vê a pessoa (ex.: avatar do topo) e nas artes
    assert url2 in c.get("/").get_data(as_text=True)
    assert c.get("/artes/foto-perfil").headers["Location"].endswith(url2)
    c.post("/perfil/foto/remover")
    assert c.get(url2).status_code == 404 and url2 not in c.get("/perfil").get_data(as_text=True)


def test_rejeita_o_que_nao_e_imagem(app):
    c = logado(app)
    for dados in [b"<svg onload=alert(1)>", b"GIF89a....", b"<html>", b""]:
        r = enviar(c, dados, "x.png", json=True)
        assert r.status_code == 400
    assert enviar(c, b"\xff\xd8\xff" + b"0" * (2 * 1024 * 1024 + 10), "g.jpg", json=True).status_code == 400


def test_foto_exige_login_e_nome_valido(app):
    anon = app.test_client()
    assert "/entrar" in enviar(anon, png_minimo()).headers["Location"]
    assert anon.get("/fotos/../t.sqlite3").status_code == 404
    assert anon.get("/fotos/naoexiste.png").status_code == 404


def test_login_google_nao_sobrescreve_foto_escolhida(app):
    from tests.test_auth import GoogleFalso, login_google
    app.extensions["google"] = GoogleFalso()
    c = app.test_client()
    login_google(c)
    assert "lh3.googleusercontent.com" in c.get("/perfil").get_data(as_text=True)  # 1º login: foto do Google
    url = enviar(c, png_minimo(), json=True).get_json()["foto"]
    c.post("/sair")
    login_google(c)  # entra de novo: a foto escolhida continua
    pagina = c.get("/perfil").get_data(as_text=True)
    assert url in pagina and "lh3.googleusercontent.com" not in pagina


def test_apagar_conta_apaga_foto(app):
    c = logado(app)
    url = enviar(c, png_minimo(), json=True).get_json()["foto"]
    c.post("/perfil/apagar", data={"confirmo": "APAGAR"})
    assert c.get(url).status_code == 404
