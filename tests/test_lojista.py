import re
from io import BytesIO
from urllib.parse import unquote

import pytest
from PIL import Image

from app import create_app
from app import data
from app.db import get_db
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                       "MODERACAO_CHAVE": "chave-de-teste"})


def html(c, url):
    return c.get(url).get_data(as_text=True)


def tok(c):
    with c.session_transaction() as s:
        s["csrf_conta"] = "tok"
    return "tok"


def lojista(app, email="loja@e.com"):
    c = app.test_client()
    r = c.post("/lojista/cadastro", data={"csrf": tok(c), "nome": "Maria", "email": email, "senha": "senha-forte-1"})
    assert r.status_code == 302 and r.location.endswith("/lojista/painel")
    return c


PERFIL = {"nome": "Pamonha da Maria", "categoria": "comida", "descricao": "Pamonha e canjica feitas na hora.",
          "onde": "Perto da Pirâmide", "whatsapp": "(83) 99999-1234", "instagram": "@pamonhamaria"}


def criar_barraca(c, **extra):
    foto = BytesIO()
    Image.new("RGB", (60, 60), "orange").save(foto, format="PNG")
    foto.seek(0)
    r = c.post("/lojista/barraca/nova", data={**PERFIL, **extra, "csrf": tok(c), "logo": (foto, "logo.png")})
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return int(r.location.rstrip("/").split("/")[-1])


def item(c, bid, nome, **extra):
    return c.post(f"/lojista/barraca/{bid}/itens", data={"csrf": tok(c), "nome": nome, "preco": "R$ 5", **extra})


def pagar(c, bid):
    r = c.post(f"/lojista/barraca/{bid}/pagar", data={"csrf": tok(c), "aceite": "sim"})
    pid = int(r.location.rstrip("/").split("/")[-1])
    c.post(f"/lojista/pagamento/{pid}/simular", data={"csrf": tok(c)})
    return pid


def moderador(app):
    m = pessoa(app, "Mod", "mod@e.com", passe=False)
    m.post("/moderacao/entrar", data={"chave": "chave-de-teste"})
    return m


def test_conta_da_loja_e_separada_da_conta_de_usuario(app):
    visita = app.test_client()
    pagina = html(visita, "/lojista")
    assert "Tem barraca no" in pagina and 'href="/lojista/planos"' in pagina
    assert visita.get("/lojista/painel").status_code == 302
    loja = lojista(app)
    assert "Oi, <em>Maria</em>" in html(loja, "/lojista/painel")
    # entrar como loja não loga como usuário do app
    assert 'aria-label="Entrar"' in html(loja, "/")
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM usuarios WHERE email = 'loja@e.com'").fetchone()[0] == 0
    # e o usuário logado não entra no painel da loja
    ana = pessoa(app, "Ana", "ana@e.com", passe=False)
    assert ana.get("/lojista/painel").status_code == 302
    # e-mail repetido, senha curta e login errado
    c = app.test_client()
    t = tok(c)
    assert c.post("/lojista/cadastro", data={"csrf": t, "nome": "X", "email": "loja@e.com", "senha": "senha-forte-1"}).status_code == 400
    assert c.post("/lojista/cadastro", data={"csrf": t, "nome": "Xu", "email": "b@e.com", "senha": "curta"}).status_code == 400
    assert c.post("/lojista/entrar", data={"csrf": t, "email": "loja@e.com", "senha": "errada-123"}).status_code == 400
    assert c.post("/lojista/entrar", data={"csrf": t, "email": "loja@e.com", "senha": "senha-forte-1"}).status_code == 302
    assert c.post("/lojista/cadastro", data={"nome": "Y", "email": "y@e.com", "senha": "senha-forte-1"}).status_code == 400  # csrf


def test_fluxo_completo_cardapio_pagamento_aprovacao_e_pedido(app):
    loja = lojista(app)
    bid = criar_barraca(loja)
    visita = app.test_client()
    assert visita.get(f"/market/b/{bid}").status_code == 404  # rascunho não aparece
    # sem item não paga
    r = loja.post(f"/lojista/barraca/{bid}/pagar", data={"csrf": tok(loja), "aceite": "sim"})
    assert "cardapio" in r.location
    # plano Barraca: até 5 itens
    for n in range(6):
        item(loja, bid, f"Item {n}", destaque="sim")
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT COUNT(*) FROM barraca_itens WHERE barraca_id = ?", (bid,)).fetchone()[0] == 5
        assert db.execute("SELECT COUNT(*) FROM barraca_itens WHERE destaque = 1").fetchone()[0] == 5
    # trocar pro Destaque libera 10
    loja.post(f"/lojista/barraca/{bid}/plano", data={"csrf": tok(loja), "plano": "destaque"})
    item(loja, bid, "Canjica")
    pagina = html(loja, f"/lojista/barraca/{bid}")
    assert "6/10 itens" in pagina and "R$ 99,90" in pagina
    # pagar (simulado) -> em análise; preço do Destaque não tem desconto de fundador
    pagar(loja, bid)
    with app.app_context():
        b = get_db().execute("SELECT * FROM barracas WHERE id = ?", (bid,)).fetchone()
        assert b["status"] == "em_analise" and b["preco_centavos"] == 9990 and b["pago_em"]
    assert visita.get(f"/market/b/{bid}").status_code == 404
    # moderação aprova
    mod = moderador(app)
    painel = html(mod, "/moderacao")
    assert "Pamonha da Maria" in painel and "Barracas pagas" in painel
    assert mod.post(f"/moderacao/barraca-loja/{bid}/aprovar").status_code == 400  # csrf
    mod.post(f"/moderacao/barraca-loja/{bid}/aprovar", data={"csrf": tok(mod)})
    publica = html(visita, f"/market/b/{bid}")
    assert "Pamonha da Maria" in publica and "loja verificada" in publica and "Canjica" in publica
    assert visita.get(f"/market/b/{bid}/logo").mimetype == "image/jpeg"
    # vitrine e Chega mais (plano Destaque)
    assert f"/market/b/{bid}" in html(visita, "/market")
    assert f"/market/b/{bid}" in html(visita, "/")
    # sem pedido pelo app: cardápio só pra ver; o contato conta o clique e abre o WhatsApp da loja
    with app.app_context():
        iid = get_db().execute("SELECT id FROM barraca_itens WHERE nome = 'Canjica'").fetchone()[0]
    assert "Pedir" not in publica and "/pedir" not in publica
    r = visita.get(f"/market/b/{bid}/whatsapp")
    assert r.location.startswith("https://wa.me/5583999991234?text=")
    assert "Vi a Pamonha da Maria no aPPZeiros" in unquote(r.location)
    # esgotado
    loja.post(f"/lojista/barraca/{bid}/itens/{iid}/esgotado", data={"csrf": tok(loja)})
    assert "Esgotado" in html(visita, f"/market/b/{bid}")
    with app.app_context():
        b = get_db().execute("SELECT visitas, cliques FROM barracas WHERE id = ?", (bid,)).fetchone()
        assert b["cliques"] == 1 and b["visitas"] >= 2
    # editar perfil depois de no ar: continua no ar, moderação confere
    loja.post(f"/lojista/barraca/{bid}/perfil", data={**PERFIL, "nome": "Pamonha da Maria 2", "csrf": tok(loja)})
    assert "Pamonha da Maria 2" in html(visita, f"/market/b/{bid}")
    assert "editou o perfil" in html(mod, "/moderacao")


def test_preco_de_fundador_e_outra_loja_nao_mexe(app):
    loja = lojista(app)
    bid = criar_barraca(loja)
    item(loja, bid, "Pamonha")
    assert "R$ 29,90" in html(loja, f"/lojista/barraca/{bid}")
    pagar(loja, bid)
    with app.app_context():
        assert get_db().execute("SELECT preco_centavos FROM barracas WHERE id = ?", (bid,)).fetchone()[0] == data.FUNDADORES_CENTAVOS
    outra = lojista(app, "outra@e.com")
    assert outra.get(f"/lojista/barraca/{bid}").status_code == 404
    assert outra.post(f"/lojista/barraca/{bid}/itens", data={"csrf": tok(outra), "nome": "Hack"}).status_code == 404
    assert outra.get(f"/market/b/{bid}").status_code == 404  # em análise: só a dona e a moderação veem
    # recusa com motivo
    mod = moderador(app)
    mod.post(f"/moderacao/barraca-loja/{bid}/recusar", data={"csrf": tok(mod), "motivo": "Logo não é da loja"})
    assert "Logo não é da loja" in html(loja, f"/lojista/barraca/{bid}")


def test_explorar_tem_area_da_loja(app):
    assert "Área da loja" in html(app.test_client(), "/explorar")


def test_loja_marca_lugar_no_mapa(app):
    loja = lojista(app)
    bid = criar_barraca(loja)
    item(loja, bid, "Pamonha")
    visita = app.test_client()
    # o mapa abre em modo "marcar minha barraca" só pra dona
    assert "Onde fica a Pamonha da Maria?" in html(loja, f"/pp-city?barraca={bid}")
    assert "Onde fica a" not in html(visita, f"/pp-city?barraca={bid}")
    outra = lojista(app, "outra@e.com")
    assert "Onde fica a" not in html(outra, f"/pp-city?barraca={bid}")
    assert outra.post(f"/lojista/barraca/{bid}/local", data={"csrf": tok(outra), "lat": -7.223, "lon": -35.888}).status_code == 404
    # fora da maquete ou sem csrf: não salva
    assert loja.post(f"/lojista/barraca/{bid}/local", data={"csrf": tok(loja), "lat": -8, "lon": -35.888}).status_code == 400
    assert loja.post(f"/lojista/barraca/{bid}/local", data={"lat": -7.223, "lon": -35.888}).status_code == 400
    r = loja.post(f"/lojista/barraca/{bid}/local", data={"csrf": tok(loja), "lat": -7.223, "lon": -35.888},
                  headers={"Accept": "application/json"})
    assert r.get_json()["voltar"].endswith(f"/lojista/barraca/{bid}#lugar")
    assert "Marcada no mapa do PP" in html(loja, f"/lojista/barraca/{bid}")
    # antes de aprovar não vira pino
    assert not [p for p in visita.get("/pp-city/pontos.json").get_json()["pontos"] if p.get("verificada")]
    pagar(loja, bid)
    mod = moderador(app)
    mod.post(f"/moderacao/barraca-loja/{bid}/aprovar", data={"csrf": tok(mod)})
    pinos = [p for p in visita.get("/pp-city/pontos.json").get_json()["pontos"] if p.get("verificada")]
    assert len(pinos) == 1 and pinos[0]["id"] == f"loja-{bid}" and pinos[0]["url"] == f"/market/b/{bid}"
    assert pinos[0]["descricao"] == "Pamonha" and pinos[0]["whatsapp"] == f"/market/b/{bid}/whatsapp"
    assert pinos[0]["destaque"] is False  # plano Barraca: pino normal; só o Destaque ganha pino maior com a logo
    assert f"/pp-city?ver=loja-{bid}" in html(visita, f"/market/b/{bid}")
    # mudar o lugar depois de no ar: continua no ar, moderação confere
    loja.post(f"/lojista/barraca/{bid}/local", data={"csrf": tok(loja), "lat": -7.224, "lon": -35.887})
    with app.app_context():
        b = get_db().execute("SELECT status, revisar, lat FROM barracas WHERE id = ?", (bid,)).fetchone()
        assert b["status"] == "aprovada" and b["revisar"] == 1 and b["lat"] == -7.224
    # tirar do mapa
    loja.post(f"/lojista/barraca/{bid}/local", data={"csrf": tok(loja), "remover": "sim"})
    assert not [p for p in visita.get("/pp-city/pontos.json").get_json()["pontos"] if p.get("verificada")]


def test_atalhos_da_loja_vao_pro_login_da_loja(app):
    visita = app.test_client()
    for url in ["/", "/market", "/explorar"]:
        assert 'href="/lojista/entrar"' in html(visita, url), url
    entrar = html(visita, "/lojista/entrar")
    assert "Entrar na loja" in entrar and 'href="/lojista/cadastro"' in entrar
    # loja já logada vai direto pro painel
    loja = lojista(app)
    r = loja.get("/lojista/entrar")
    assert r.status_code == 302 and r.headers["Location"].endswith("/lojista/painel")


def test_paginas_da_area_da_loja(app):
    visita = app.test_client()
    inicio = html(visita, "/lojista")
    assert "Como funciona" in inicio and 'href="/lojista/planos"' in inicio and "Lote de fundadores" in inicio
    planos = html(visita, "/lojista/planos")
    assert "Escolhe teu" in planos and "R$ 29,90" in planos and "R$ 99,90" in planos and 'href="/lojista/cadastro"' in planos
    entrar = html(visita, "/lojista/entrar")
    assert "Esqueci minha senha" in entrar and "assunto=loja" in entrar
    contato = html(visita, "/contato?assunto=loja&mensagem=Esqueci+a+senha")
    assert 'value="loja" selected' in contato and "Esqueci a senha</textarea>" in contato


def test_cadastro_com_nome_da_loja_ja_cria_a_barraca(app):
    c = app.test_client()
    r = c.post("/lojista/cadastro", data={"csrf": tok(c), "loja": "Barraca do Zé", "nome": "José Silva",
                                           "email": "ze@loja.com", "senha": "senha-forte-1"})
    assert r.status_code == 302 and "/perfil" in r.location
    perfil = html(c, r.location)
    assert 'value="Barraca do Zé"' in perfil
    # sem nome da loja quando o campo vem vazio: não cria
    d = app.test_client()
    assert d.post("/lojista/cadastro", data={"csrf": tok(d), "loja": " ", "nome": "Ana", "email": "a@loja.com",
                                              "senha": "senha-forte-1"}).status_code == 400
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM barracas").fetchone()[0] == 1
