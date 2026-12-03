import re
from io import BytesIO

import pytest
from PIL import Image

from app import create_app
from app.market import instagram_limpo, whatsapp_limpo
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                       "MODERACAO_CHAVE": "chave-de-teste"})


def html(c, url):
    return c.get(url).get_data(as_text=True)


def csrf(c, url="/market/minha-loja"):
    return re.search(r'name="csrf" value="([^"]+)"', html(c, url)).group(1)


def moderador(app):
    m = pessoa(app, "Mod", "mod@e.com", passe=False)
    m.post("/moderacao/entrar", data={"chave": "chave-de-teste"})
    return m


LOJA = {"nome": "Pamonha da Dona Maria", "categoria": "comida", "descricao": "Pamonha, canjica e milho cozido.",
        "preco_desde": "R$ 5", "onde": "Perto da Pirâmide", "whatsapp": "(83) 99999-1234", "instagram": "@pamonhamaria"}


def test_contatos_validados():
    assert whatsapp_limpo("(83) 99999-1234") == "5583999991234"
    assert whatsapp_limpo("+55 83 3333-1234") == "558333331234"
    assert whatsapp_limpo("") is None
    for ruim in ["123", "1 800 555 1234 5678"]:
        with pytest.raises(ValueError):
            whatsapp_limpo(ruim)
    assert instagram_limpo("https://www.instagram.com/pamonha.maria/") == "pamonha.maria"
    assert instagram_limpo("@pamonha_maria") == "pamonha_maria"
    with pytest.raises(ValueError):
        instagram_limpo("javascript:alert(1)")


def test_loja_so_aparece_depois_de_aprovada(app):
    ana = pessoa(app, "Ana", "ana@e.com", passe=False)
    visita = app.test_client()
    vazio = html(visita, "/market")
    assert "Área da loja" in vazio and "/lojista/entrar" in vazio and "Aféto Confeitaria" in vazio
    assert vazio.count("👀 Exemplo") == 1 and "São João Drinks" in vazio
    vitrine_logada = html(ana, "/market")
    assert "Aféto Confeitaria" in vitrine_logada
    assert "/market/exemplo/" not in vitrine_logada and "São João Drinks" not in vitrine_logada
    assert "Sabores do Milho" in vazio and "Look do PP" in vazio
    # visitante precisa entrar pra abrir loja
    assert visita.get("/market/minha-loja").status_code == 302
    foto = BytesIO()
    Image.new("RGB", (80, 60), "orange").save(foto, format="PNG")
    foto.seek(0)
    r = ana.post("/market/minha-loja", data={**LOJA, "csrf": csrf(ana), "foto": (foto, "loja.png")})
    assert r.status_code == 302
    assert "Em análise" in html(ana, "/market/minha-loja")
    lid = int(re.search(r"/market/loja/(\d+)", html(ana, "/market/minha-loja")).group(1))
    # ninguém vê antes da moderação
    assert "Pamonha da Dona Maria" not in html(visita, "/market")
    assert visita.get(f"/market/loja/{lid}").status_code == 404
    assert visita.get(f"/market/loja/{lid}/foto").status_code == 404
    assert ana.get(f"/market/loja/{lid}").status_code == 200
    mod = moderador(app)
    painel = html(mod, "/moderacao")
    assert "Pamonha da Dona Maria" in painel
    token = re.search(r'name="csrf" value="([^"]+)"', painel).group(1)
    assert mod.post(f"/moderacao/loja/{lid}/aprovar").status_code == 400  # sem csrf
    mod.post(f"/moderacao/loja/{lid}/aprovar", data={"csrf": token})
    vitrine = html(visita, "/market")
    assert "Pamonha da Dona Maria" in vitrine and "A partir de R$ 5" in vitrine
    vitrine_logada = html(ana, "/market")
    assert "Pamonha da Dona Maria" in vitrine_logada and "/market/exemplo/" not in vitrine_logada
    assert "Aféto Confeitaria" in vitrine  # loja fixa continua junto com as outras
    assert "Pamonha da Dona Maria" not in html(visita, "/market?categoria=look")
    loja = html(visita, f"/market/loja/{lid}")
    assert "https://wa.me/5583999991234?text=" in loja and "https://instagram.com/pamonhamaria" in loja
    assert visita.get(f"/market/loja/{lid}/foto").mimetype == "image/jpeg"
    # editar manda de volta pra revisão
    ana.post("/market/minha-loja", data={**LOJA, "nome": "Pamonha da Maria", "csrf": csrf(ana)})
    assert "Pamonha da Maria" not in html(visita, "/market")
    assert "Em análise" in html(ana, "/market/minha-loja")
    # recusa com motivo, que o vendedor vê
    mod.post(f"/moderacao/loja/{lid}/recusar", data={"csrf": token, "motivo": "Foto não mostra o produto"})
    assert "Foto não mostra o produto" in html(ana, "/market/minha-loja")
    # apagar
    ana.post("/market/minha-loja/apagar", data={"csrf": csrf(ana)})
    assert ana.get(f"/market/loja/{lid}").status_code == 404


def test_loja_exige_contato_18_anos_e_csrf(app):
    ana = pessoa(app, "Ana", "ana@e.com", passe=False)
    token = csrf(ana)
    assert ana.post("/market/minha-loja", data=LOJA).status_code == 400
    r = ana.post("/market/minha-loja", data={**LOJA, "csrf": token, "whatsapp": "", "instagram": ""})
    assert r.status_code == 400 and "pelo menos um contato" in r.get_data(as_text=True)
    r = ana.post("/market/minha-loja", data={**LOJA, "csrf": token, "whatsapp": "123"})
    assert r.status_code == 400 and "WhatsApp inválido" in r.get_data(as_text=True)
    jovem = pessoa(app, "Jovem", "jovem@e.com", nascimento="2015-01-01", passe=False)
    assert "precisa ter 18 anos" in html(jovem, "/market/minha-loja")
    with jovem.session_transaction() as sessao:
        sessao["csrf_conta"] = "token-jovem"
    assert jovem.post("/market/minha-loja", data={**LOJA, "csrf": "token-jovem"}).status_code == 403


def test_explorar_tem_pp_market_e_afeto_como_loja(app):
    visita = app.test_client()
    assert "PP Market" in html(visita, "/explorar")
    assert "/market/afeto" in html(visita, "/market")
    pagina = html(visita, "/market/afeto")
    assert "Aféto Confeitaria" in pagina and "https://wa.me/5583994092092?text=" in pagina
    assert "https://instagram.com/afetocg" in pagina and "Só tu" not in pagina
    assert visita.get("/market/nao-existe").status_code == 404


def test_lojas_de_exemplo_marcadas_e_somem_com_lojas_reais(app):
    from app import market
    visita = app.test_client()
    pagina = html(visita, "/market/exemplo/sao-joao-drinks")
    assert "Esta loja é um exemplo" in pagina and "Quentão" in pagina and "wa.me" not in pagina
    for exemplo in market.LOJAS_EXEMPLO:
        catalogo = html(visita, f"/market/exemplo/{exemplo['slug']}")
        assert catalogo.count('class="cartao market-catalogo-item"') == len(exemplo["itens"])
        imagens = re.findall(r'src="(/static/market-exemplos/[^"]+)"', catalogo)
        assert len(imagens) == len(exemplo["itens"]) + 1
        assert all(visita.get(foto).mimetype == "image/webp" for foto in imagens)
        assert all(preco in catalogo for _, preco, _, _ in exemplo["itens"])
    for categoria, nome in [("comida", "Sabores do Milho"), ("look", "Look do PP")]:
        vitrine = html(visita, f"/market?categoria={categoria}")
        assert nome in vitrine and "👀 Exemplo" not in vitrine
    sabores = html(visita, "/market/exemplo/sabores-do-milho")
    assert "4 itens" in sabores and "Milho cozido" in sabores
    assert 'href="/pp-city?ver=exemplo-sabores-do-milho#pp-city-mapa"' in sabores
    mapa = html(visita, "/pp-city?ver=exemplo-sabores-do-milho")
    assert '"exemplo": true' in mapa and '"lat": -7.2219238' in mapa and '"lon": -35.8895756' in mapa
    assert "sabores-do-milho/logo.webp" in mapa and "Pamonha doce" in mapa
    assert "data-ponto-exemplo" not in html(visita, "/pp-city")
    assert visita.get("/pp-city/pontos.json").json == {"pontos": []}
    conta = pessoa(app, "Bia", "bia@e.com", passe=False)
    antigo_link = conta.get("/market/exemplo/sabores-do-milho")
    assert antigo_link.status_code == 302 and antigo_link.location.endswith("/market?categoria=comida")
    assert "data-ponto-exemplo" not in html(conta, "/pp-city?ver=exemplo-sabores-do-milho")
    assert visita.get("/market/exemplo/cantinho-do-artesao").status_code == 404
    assert visita.get("/market/exemplo/nao-existe").status_code == 404
    assert "Look do PP" in html(visita, "/market?categoria=look") and "Look do PP" not in html(visita, "/market?categoria=comida")
    # com lojas reais suficientes, os exemplos saem da vitrine
    antes = market.MIN_LOJAS_REAIS
    market.MIN_LOJAS_REAIS = 0
    try:
        assert "👀 Exemplo" not in html(visita, "/market")
    finally:
        market.MIN_LOJAS_REAIS = antes
