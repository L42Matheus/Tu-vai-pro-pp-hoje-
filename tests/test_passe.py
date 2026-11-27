import pytest

from app import create_app, pagamentos
from app.pagamentos import APROVADO, Cobranca, PENDENTE


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


@pytest.fixture
def client(app):
    return app.test_client()


def entrar(client, email="teste@exemplo.com", nascimento="1995-06-24"):
    client.post("/entrar/demo", data={"nome": "Teste", "email": email})
    if nascimento:
        client.post("/perfil", data={"nome": "Teste", "nascimento": nascimento})


def gerar_pix(client, email="teste@exemplo.com"):
    entrar(client, email)
    r = client.post("/passe/comprar", data={"aceite": "sim"})
    assert r.status_code == 302, r.data
    return int(r.headers["Location"].split("/")[-1])


class ProvedorFalso:
    """Imita o Mercado Pago sem rede."""
    nome = "mercadopago"
    demonstracao = False

    def __init__(self):
        self.status = {}

    def criar_pix(self, valor_centavos, descricao, email, referencia, notificacao_url):
        externo = str(1000 + len(self.status))
        self.status[externo] = PENDENTE
        self.ultimo = dict(valor=valor_centavos, email=email, ref=referencia, url=notificacao_url)
        return Cobranca(externo, PENDENTE, "00020126PIXREAL", "iVBORw0KGgo=", "2999-01-01T00:00:00+00:00")

    def consultar(self, externo_id):
        return self.status[externo_id]


def test_sem_passe_social_bloqueado(client):
    client.get("/")
    # visitante vai pro login
    r = client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"})
    assert "/entrar" in r.headers["Location"]
    entrar(client)
    r = client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/passe")
    assert client.post("/bora-junto/1/entrar").headers["Location"].endswith("/passe")
    assert client.post("/bora-junto/criar", data={"nome": "X"}).headers["Location"].endswith("/passe")
    r = client.post("/correio/1/responder", data={"acao": "retribuir"})
    assert r.headers["Location"].endswith("/passe")
    # recusar continua livre
    assert client.post("/correio/1/responder", data={"acao": "recusar"}).status_code == 302


def test_gratis_continua_gratis(client):
    for url in ["/meu-sao-joao", "/resenha", "/guia?orcamento=100", "/passaporte"]:
        assert client.get(url).status_code == 200
    assert client.post("/meu-sao-joao/dia/1").status_code == 302


def test_pagina_mostra_preco(client):
    html = client.get("/passe").get_data(as_text=True)
    assert "R$ 14,90" in html and "Modo demonstração" in html


def test_comprar_exige_login_e_aceite(client):
    r = client.post("/passe/comprar", data={"aceite": "sim"})
    assert "/entrar" in r.headers["Location"]
    entrar(client)
    r = client.post("/passe/comprar", data={}, follow_redirects=True)
    assert "condições" in r.get_data(as_text=True)


def test_fluxo_demonstracao_libera_social(client):
    pag = gerar_pix(client)
    html = client.get(f"/passe/pagamento/{pag}").get_data(as_text=True)
    assert "Simular pagamento aprovado" in html and "R$ 14,90" in html
    assert client.get(f"/passe/pagamento/{pag}/status").get_json() == {"status": "pendente"}
    client.post(f"/passe/pagamento/{pag}/simular")
    assert client.get(f"/passe/pagamento/{pag}/status").get_json() == {"status": "aprovado"}
    assert "Bem-vindo(a) ao" in client.get(f"/passe/pagamento/{pag}").get_data(as_text=True)
    r = client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"}, follow_redirects=True)
    assert "Deu match" in r.get_data(as_text=True)
    # com passe, não gera outra cobrança
    assert client.post("/passe/comprar", data={"aceite": "sim"}).headers["Location"].endswith("/passe")


def test_pagamento_de_outro_usuario_404(app):
    a, b = app.test_client(), app.test_client()
    pag = gerar_pix(a)
    entrar(b, "outro@exemplo.com")
    assert b.get(f"/passe/pagamento/{pag}").status_code == 404
    assert b.post(f"/passe/pagamento/{pag}/simular").status_code == 404


def test_mercadopago_webhook_aprova(app, client):
    falso = ProvedorFalso()
    app.extensions["pagamentos"] = falso
    pag = gerar_pix(client)
    assert falso.ultimo["email"] == "teste@exemplo.com"
    assert falso.ultimo["valor"] == 1490 and falso.ultimo["ref"] == f"tuvai-{pag}"
    html = client.get(f"/passe/pagamento/{pag}").get_data(as_text=True)
    assert "00020126PIXREAL" in html and "Simular" not in html
    # simular não existe com provedor real
    assert client.post(f"/passe/pagamento/{pag}/simular").status_code == 404
    # webhook com pagamento ainda pendente não libera
    client.post("/webhooks/mercadopago", json={"type": "payment", "data": {"id": "1000"}})
    assert client.get(f"/passe/pagamento/{pag}/status").get_json()["status"] == "pendente"
    # banco confirmou: o webhook consulta a API e libera
    falso.status["1000"] = APROVADO
    assert client.post("/webhooks/mercadopago", json={"type": "payment", "data": {"id": "1000"}}).status_code == 200
    assert client.get(f"/passe/pagamento/{pag}/status").get_json()["status"] == "aprovado"
    assert client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"}).headers["Location"].endswith("/correio")
    # estorno (reembolso em 7 dias) revoga o passe
    falso.status["1000"] = "cancelado"
    client.post("/webhooks/mercadopago", json={"type": "payment", "data": {"id": "1000"}})
    assert client.get(f"/passe/pagamento/{pag}/status").get_json()["status"] == "cancelado"
    assert client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"}).headers["Location"].endswith("/passe")


def test_webhook_ignora_desconhecidos(app, client):
    app.extensions["pagamentos"] = ProvedorFalso()
    assert client.post("/webhooks/mercadopago", json={"type": "payment", "data": {"id": "999"}}).status_code == 200
    assert client.post("/webhooks/mercadopago", json={"type": "merchant_order"}).status_code == 200


def test_provedor_padrao_sem_token_e_simulado():
    assert pagamentos.criar_provedor({}).nome == "simulado"
    assert pagamentos.criar_provedor({"MP_ACCESS_TOKEN": "x"}).nome == "mercadopago"


def test_manifest_e_icones(client):
    assert client.get("/static/manifest.webmanifest").status_code == 200
    assert client.get("/static/icones/icone-192.png").status_code == 200
