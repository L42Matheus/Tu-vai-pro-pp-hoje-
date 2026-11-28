import pytest

from app import create_app
from app.db import get_db
from app.pagamentos import APROVADO, EXPIRADO
from tests.test_cartas import html, pessoa
from tests.test_passe import ProvedorFalso


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "pix.sqlite3"), "MP_ACCESS_TOKEN": None})


def checkout(de, para, **extra):
    return de.post("/correio/enviar", data={"destino": f"u:{para.uid}", "mensagem": "Oi, sumido!", **extra}).location


@pytest.mark.parametrize("primeiro", ["consulta", "webhook"])
def test_pix_entrega_uma_vez(app, primeiro):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    falso = app.extensions["pagamentos"] = ProvedorFalso()
    for pagina in ["/meu-par", "/correio"]:
        assert "Pagar R$ 1,99 e enviar" in html(ana, pagina)
    url = checkout(ana, bia, valor_centavos="1")
    assert falso.ultimo["valor"] == 199
    assert checkout(ana, bia) == url and len(falso.status) == 1
    assert "Oi, sumido!" in html(ana, url)
    assert "Oi, sumido!" not in html(bia)
    assert bia.get(url).status_code == 404
    assert ana.post(url + "/simular").status_code == 404
    falso.status["1000"] = APROVADO
    aviso = {"type": "payment", "data": {"id": "1000"}}
    if primeiro == "consulta":
        assert ana.get(url + "/status").json["status"] == APROVADO
    else:
        assert bia.post("/webhooks/mercadopago", json=aviso).status_code == 200
    assert "Oi, sumido!" in html(bia)
    ana.post("/webhooks/mercadopago", json=aviso)
    assert "Correio enviado" in html(ana, url)
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM cartas").fetchone()[0] == 1


def test_pix_expirado_nao_entrega(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    falso = app.extensions["pagamentos"] = ProvedorFalso()
    url = checkout(ana, bia)
    falso.status["1000"] = EXPIRADO
    assert "Esse Pix expirou" in html(ana, url)
    assert "Oi, sumido!" not in html(bia)
    assert checkout(ana, bia) != url


def test_indisponivel_apos_pix_preserva_um_credito(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    url = checkout(ana, bia)
    bia.post("/meu-par/desativar")
    ana.post(url + "/simular")
    assert "bilhete de crédito" in html(ana, url)
    assert "Oi, sumido!" not in html(bia)
    assert "Usar meu crédito e enviar" in html(ana)
    assert checkout(ana, cris, usar_credito="sim") == url
    assert "Oi, sumido!" in html(cris)
    assert "Usar meu crédito e enviar" not in html(ana)
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM pedidos_correio").fetchone()[0] == 1
