import pytest

from app import city, create_app
from tests.test_moderacao import moderador
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                       "MODERACAO_CHAVE": "chave-de-teste"})


def token(c):
    with c.session_transaction() as s:
        s["csrf_conta"] = "tok"
    return {"X-CSRF": "tok"}


def dar_passe(c):
    r = c.post("/passe/comprar", data={"aceite": "sim"})
    c.post(r.headers["Location"] + "/simular")


PALCO = {"nome": "Palco principal", "tipo": "palco", "descricao": "Shows a partir das 21h", "lat": -7.2240, "lon": -35.8875}


def test_mapa_abre_pra_todo_mundo_e_so_moderacao_marca(app):
    visita = app.test_client()
    pagina = visita.get("/pp-city").get_data(as_text=True)
    assert "pp-city-mapa" in pagina and "vendor/three-0.170.0/three.module.min.js" in pagina and "pp-city/cena.json" in pagina
    assert "Modo moderação" not in pagina
    assert 'aria-label="Filtrar pontos do mapa"' in pagina
    assert 'data-tipos="" aria-pressed="true"' in pagina
    assert 'data-tipos="comida comer beber"' in pagina
    assert 'data-tipos="barraca"' in pagina
    assert 'data-tipos="banheiro saude farmacia servicos"' in pagina
    assert 'data-tipos="transporte"' in pagina
    assert 'aria-controls="pp-city-programacao"' in pagina
    assert visita.get("/pp-city/pontos.json").json == {"pontos": []}
    ana = pessoa(app, "Ana", "ana@e.com", passe=False)
    assert ana.post("/pp-city/pontos", json=PALCO, headers=token(ana)).status_code == 404
    mod = moderador(app)
    assert "Modo moderação" in mod.get("/pp-city").get_data(as_text=True)
    assert mod.post("/pp-city/pontos", json=PALCO).status_code == 400  # sem csrf
    r = mod.post("/pp-city/pontos", json=PALCO, headers=token(mod))
    assert r.status_code == 201 and r.json["ponto"]["emoji"] == "🎤"
    ponto = visita.get("/pp-city/pontos.json").json["pontos"][0]
    assert ponto["nome"] == "Palco principal" and abs(ponto["lat"] - -7.2240) < 1e-6 and abs(ponto["lon"] - -35.8875) < 1e-6
    assert ana.post(f"/pp-city/pontos/{ponto['id']}/apagar", headers=token(ana)).status_code == 403
    assert mod.post(f"/pp-city/pontos/{ponto['id']}/apagar", headers=token(mod)).status_code == 204
    assert visita.get("/pp-city/pontos.json").json == {"pontos": []}


def test_visita_ao_mapa_expira_sem_reiniciar_ao_atualizar(app, monkeypatch):
    agora = 1000
    monkeypatch.setattr(city, "time", lambda: agora)
    visita = app.test_client()
    visita.get("/")
    cookie_sessao = app.config["SESSION_COOKIE_NAME"]
    cookie_antes_do_mapa = visita.get_cookie(cookie_sessao).value
    assert 'data-segundos="60"' in visita.get("/pp-city").get_data(as_text=True)
    cena = visita.get("/pp-city/cena.json")
    assert cena.status_code == 200
    assert cena.json["predios"]
    assert visita.get("/static/pp-city/cena.json").status_code == 404

    agora += 20
    assert 'data-segundos="40"' in visita.get("/pp-city").get_data(as_text=True)
    outra_aba = app.test_client()
    outra_aba.set_cookie(cookie_sessao, cookie_antes_do_mapa)
    # outra aba com a sessão de antes do mapa, no mesmo IP: não ganha prévia nova
    assert outra_aba.get("/pp-city").location == "/passe?origem=pp-city"
    agora += 40
    oferta = "/passe?origem=pp-city"
    resposta = visita.get("/pp-city?ver=exemplo-sabores-do-milho")
    assert resposta.status_code == 302 and resposta.location == oferta
    for dado in ("cena", "pontos", "agora"):
        bloqueado = visita.get(f"/pp-city/{dado}.json")
        assert bloqueado.status_code == 403 and bloqueado.json["proximo"] == oferta
    pagina_passe = visita.get(oferta).get_data(as_text=True)
    assert "Teu tempo de visita acabou" in pagina_passe
    assert 'href="/explorar" aria-label="Voltar para Explorar"' in pagina_passe

    # conta grátis não libera o mapa: só o Passe
    visita.post("/entrar/demo", data={"nome": "Ana", "email": "ana@e.com"})
    assert visita.get("/pp-city").location == oferta
    dar_passe(visita)
    pagina = visita.get("/pp-city").get_data(as_text=True)
    assert "pp-city-mapa" in pagina and "data-segundos" not in pagina
    assert visita.get("/pp-city/cena.json").status_code == 200


def test_visita_mantem_prazo_ao_navegar_e_trocar_de_sessao(app, monkeypatch):
    agora = 1000
    monkeypatch.setattr(city, "time", lambda: agora)
    visita = app.test_client()
    visita.get("/pp-city")
    cookie_sessao = app.config["SESSION_COOKIE_NAME"]
    assert visita.get_cookie(city.COOKIE_VISITA, path="/pp-city") is not None
    visita.delete_cookie(cookie_sessao)

    agora += 35
    for caminho in ("/explorar", "/market", "/resenha"):
        assert visita.get(caminho).status_code == 200
    assert 'data-segundos="25"' in visita.get("/pp-city").get_data(as_text=True)

    agora += 25
    visita.delete_cookie(cookie_sessao)
    assert visita.get("/pp-city").location == "/passe?origem=pp-city"

    visita.post("/entrar/demo", data={"nome": "Ana", "email": "ana@e.com"})
    assert visita.get("/pp-city").location == "/passe?origem=pp-city"  # conta sem Passe
    dar_passe(visita)
    assert visita.get("/pp-city").status_code == 200
    visita.post("/sair")
    assert visita.get("/pp-city").location == "/passe?origem=pp-city"


def test_ponto_validado(app):
    mod = moderador(app)
    h = token(mod)
    for ruim in [{**PALCO, "nome": " "}, {**PALCO, "tipo": "xyz"}, {**PALCO, "lat": -23.55, "lon": -46.63},
                 {**PALCO, "lat": "abc"}]:
        assert mod.post("/pp-city/pontos", json=ruim, headers=h).status_code == 400


def test_explorar_tem_pp_city(app):
    assert "PP City" in app.test_client().get("/explorar").get_data(as_text=True)


MARCA = {"nome": "Banheiro do palco", "tipo": "banheiro", "descricao": "Perto da entrada principal",
         "lat": -7.2240, "lon": -35.8875}


def test_galera_marca_ponto_e_tres_denuncias_tiram_do_ar(app):
    visita = app.test_client()
    assert visita.post("/pp-city/marcacoes", json=MARCA).status_code == 401
    assert "Entra na tua conta pra marcar" in visita.get("/pp-city").get_data(as_text=True)
    assert 'data-acao="marcar"' not in visita.get("/pp-city").get_data(as_text=True)
    ze = pessoa(app, "Zé", "ze@e.com")  # com Passe: sem ele, o mapa não abre depois da prévia
    pagina = ze.get("/pp-city").get_data(as_text=True)
    assert "Ajuda a montar o mapa" in pagina and 'data-acao="marcar"' in pagina
    assert 'value="barraca"' not in pagina and 'name="whatsapp"' not in pagina
    assert 'href="/lojista/entrar"' in pagina
    assert ze.post("/pp-city/marcacoes", json=MARCA).status_code == 400  # sem csrf
    r = ze.post("/pp-city/marcacoes", json=MARCA, headers=token(ze))
    assert r.status_code == 201
    ponto = r.json["ponto"]
    assert ponto["da_galera"] and ponto["meu"] and "whatsapp" not in ponto
    # aparece na hora pra todo mundo
    assert [p["nome"] for p in visita.get("/pp-city/pontos.json").json["pontos"]] == [MARCA["nome"]]
    # quem marcou não denuncia o próprio ponto
    assert ze.post(f"/pp-city/pontos/{ponto['id']}/denunciar", json={"motivo": "nao_existe"}, headers=token(ze)).status_code == 403
    for i in range(3):
        c = pessoa(app, f"P{i}", f"p{i}@e.com", passe=False)
        r = c.post(f"/pp-city/pontos/{ponto['id']}/denunciar", json={"motivo": "lugar_errado"}, headers=token(c))
        # a mesma pessoa denunciando duas vezes conta uma só
        c.post(f"/pp-city/pontos/{ponto['id']}/denunciar", json={"motivo": "lugar_errado"}, headers=token(c))
        assert r.json["escondida"] == (i == 2)
    assert visita.get("/pp-city/pontos.json").json["pontos"] == []
    mod = moderador(app)
    painel = mod.get("/moderacao").get_data(as_text=True)
    assert MARCA["nome"] in painel and "3 denúncias" in painel and "Lugar errado" in painel
    with mod.session_transaction() as s:
        s["csrf_conta"] = "tok"
    mod.post(f"/moderacao/barraca/{ponto['id']}/restaurar", data={"csrf": "tok"})
    assert [p["nome"] for p in visita.get("/pp-city/pontos.json").json["pontos"]] == [MARCA["nome"]]
    # dono apaga o próprio ponto
    assert ze.post(f"/pp-city/pontos/{ponto['id']}/apagar", headers=token(ze)).status_code == 204
    assert visita.get("/pp-city/pontos.json").json["pontos"] == []


def test_limite_de_marcacoes_e_validacao(app):
    ze = pessoa(app, "Zé", "ze@e.com", passe=False)
    h = token(ze)
    barraca = ze.post("/pp-city/marcacoes", json={**MARCA, "tipo": "barraca"}, headers=h)
    assert barraca.status_code == 403 and "Área da loja" in barraca.json["erro"]
    contato = ze.post("/pp-city/marcacoes", json={**MARCA, "whatsapp": "(83) 99999-1234"}, headers=h)
    assert contato.status_code == 400 and "Área da loja" in contato.json["erro"]
    assert ze.post("/pp-city/marcacoes", json={**MARCA, "tipo": "xyz"}, headers=h).status_code == 400
    assert ze.post("/pp-city/marcacoes", json={**MARCA, "lat": -7.30}, headers=h).status_code == 400
    for i in range(5):
        assert ze.post("/pp-city/marcacoes", json={**MARCA, "nome": f"Ponto {i}", "tipo": "banheiro"}, headers=h).status_code == 201
    r = ze.post("/pp-city/marcacoes", json=MARCA, headers=h)
    assert r.status_code == 400 and "até 5 pontos" in r.json["erro"]


def test_noite_sabe_o_que_passou_o_que_ta_rolando_e_o_proximo():
    from datetime import datetime
    from app.city import FUSO_CG, noite
    # sexta, 21h30: quadrilha passou, trio pé de serra agora, show principal às 23h
    n = noite(datetime(2027, 6, 18, 21, 30, tzinfo=FUSO_CG))
    assert n["dia"] == "Sexta" and n["hoje"]
    assert [s["estado"] for s in n["shows"]] == ["passou", "agora", "proximo"]
    assert n["agora"]["nome"] == "Trio pé de serra" and n["proximo"]["falta_min"] == 90
    # sábado 1h da manhã ainda é a noite de sexta (a noite vira às 6h)
    assert noite(datetime(2027, 6, 19, 1, 0, tzinfo=FUSO_CG))["dia"] == "Sexta"
    # domingo 0h30 ainda é a noite de sábado: "Forró até amanhecer" (00h) tá rolando
    sab = noite(datetime(2027, 6, 20, 0, 30, tzinfo=FUSO_CG))
    assert sab["dia"] == "Sábado" and sab["agora"]["nome"] == "Forró até amanhecer"
    # terça: sem show, mostra a próxima noite com programação
    ter = noite(datetime(2027, 6, 22, 20, 0, tzinfo=FUSO_CG))
    assert ter["dia"] == "Sexta" and not ter["hoje"] and ter["agora"] is None


def test_agora_json(app):
    visita = app.test_client()
    r = visita.get("/pp-city/agora.json").json
    assert {"dia", "shows", "evento", "barracas", "pontos", "turmas"} <= set(r)
    assert r["turmas"] == [] and r["barracas"] == 0


def test_aba_anonima_nao_renova_a_previa_sem_limite(app, monkeypatch):
    agora = 1000
    monkeypatch.setattr(city, "time", lambda: agora)
    # cada aba anônima é um navegador "novo", mas do mesmo IP
    for _ in range(city.PREVIAS_POR_IP):
        assert 'data-segundos="60"' in app.test_client().get("/pp-city").get_data(as_text=True)
    anonima = app.test_client()
    assert anonima.get("/pp-city").location == "/passe?origem=pp-city"
    assert anonima.get("/pp-city/cena.json").status_code == 403
    # conta grátis no mesmo IP também não ganha prévia nova; com o Passe, o mapa abre
    anonima.post("/entrar/demo", data={"nome": "Ana", "email": "ana@e.com"})
    assert anonima.get("/pp-city").location == "/passe?origem=pp-city"
    dar_passe(anonima)
    assert anonima.get("/pp-city").status_code == 200
    # outro IP tem as prévias dele
    outro = app.test_client()
    assert 'data-segundos="60"' in outro.get("/pp-city", environ_base={"REMOTE_ADDR": "10.0.0.9"}).get_data(as_text=True)
    # passado um dia, o IP ganha prévias de novo
    agora += city.JANELA_PREVIAS + 1
    assert 'data-segundos="60"' in app.test_client().get("/pp-city").get_data(as_text=True)
