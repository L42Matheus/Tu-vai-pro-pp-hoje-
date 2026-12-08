import json
import re

import pytest

from app import artes, create_app


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


@pytest.fixture
def client(app):
    return app.test_client()


def dados_da_pagina(html):
    return json.loads(re.search(r"const dados = (\{.*?\});", html).group(1))


def test_paginas_de_arte_abrem_para_visitante(client):
    for tipo in ["contador", "rg", "invalido"]:
        r = client.get(f"/artes?tipo={tipo}")
        assert r.status_code == 200 and b"artes.js" in r.data
    assert client.get("/static/artes.js").status_code == 200


def test_dados_do_contador(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    client.post("/meu-sao-joao/dia/1")
    client.post("/meu-sao-joao/dia/2")
    d = dados_da_pagina(client.get("/artes").get_data(as_text=True))
    assert d["dias"] == 2 and d["total"] == 30 and d["titulo"] == "Estreante do PP" and d["passe"] is False
    assert re.fullmatch(r"CG-2027-\d{6}", d["rg"])


def test_salvar_rg_valida_opcoes(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    client.post("/artes/rg", data={"nome": "Lu", "apelido": "Lu do Xote", "cidade": "Patos – PB",
                                    "tipo": "Pé de serra raiz", "danca": "Inventada", "comida": "Pamonha",
                                    "artista": "Trio Nordestino"})
    d = dados_da_pagina(client.get("/artes?tipo=rg").get_data(as_text=True))
    assert d["apelido"] == "Lu do Xote" and d["tipo"] == "Pé de serra raiz" and d["danca"] == ""
    assert d["cidade"] == "Patos – PB" and d["comida"] == "Pamonha"


def test_dados_escapados_no_script(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    client.post("/artes/rg", data={"nome": "</script><script>alert(1)</script>"})
    html = client.get("/artes?tipo=rg").get_data(as_text=True)
    assert "</script><script>alert(1)" not in html


def test_foto_perfil_so_do_google(client):
    assert client.get("/artes/foto-perfil").status_code == 404  # visitante
    assert artes._foto_permitida("https://lh3.googleusercontent.com/a/x")
    for ruim in ["http://lh3.googleusercontent.com/x", "https://evil.com/x",
                 "https://googleusercontent.com.evil.com/x", "file:///etc/passwd", "https://169.254.169.254/"]:
        assert not artes._foto_permitida(ruim), ruim


def test_meu_sj_aponta_para_artes(client):
    assert 'href="/artes"' in client.get("/meu-sao-joao").get_data(as_text=True)
