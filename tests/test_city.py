import pytest

from app import create_app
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


PALCO = {"nome": "Palco principal", "tipo": "palco", "descricao": "Shows a partir das 21h", "lat": -7.2240, "lon": -35.8875}


def test_mapa_abre_pra_todo_mundo_e_so_moderacao_marca(app):
    visita = app.test_client()
    pagina = visita.get("/pp-city").get_data(as_text=True)
    assert "pp-city-mapa" in pagina and "vendor/three-0.170.0/three.module.min.js" in pagina and "pp-city/cena.json" in pagina
    assert "Modo moderação" not in pagina and "Mostrar no mapa" in pagina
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


def test_ponto_validado(app):
    mod = moderador(app)
    h = token(mod)
    for ruim in [{**PALCO, "nome": " "}, {**PALCO, "tipo": "xyz"}, {**PALCO, "lat": -23.55, "lon": -46.63},
                 {**PALCO, "lat": "abc"}]:
        assert mod.post("/pp-city/pontos", json=ruim, headers=h).status_code == 400


def test_explorar_tem_pp_city(app):
    assert "PP City" in app.test_client().get("/explorar").get_data(as_text=True)


MARCA = {"nome": "Barraca do Zé", "tipo": "barraca", "descricao": "Milho e pamonha", "whatsapp": "(83) 99999-1234",
         "lat": -7.2240, "lon": -35.8875}


def test_galera_marca_ponto_e_tres_denuncias_tiram_do_ar(app):
    visita = app.test_client()
    assert visita.post("/pp-city/marcacoes", json=MARCA).status_code == 401
    assert "Entra na tua conta pra marcar" in visita.get("/pp-city").get_data(as_text=True)
    ze = pessoa(app, "Zé", "ze@e.com", passe=False)
    assert "Ajuda a montar o mapa" in ze.get("/pp-city").get_data(as_text=True)
    assert ze.post("/pp-city/marcacoes", json=MARCA).status_code == 400  # sem csrf
    r = ze.post("/pp-city/marcacoes", json=MARCA, headers=token(ze))
    assert r.status_code == 201
    ponto = r.json["ponto"]
    assert ponto["da_galera"] and ponto["meu"] and ponto["whatsapp"].startswith("https://wa.me/5583999991234?text=")
    # aparece na hora pra todo mundo
    assert [p["nome"] for p in visita.get("/pp-city/pontos.json").json["pontos"]] == ["Barraca do Zé"]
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
    assert "Barraca do Zé" in painel and "3 denúncias" in painel and "Lugar errado" in painel
    with mod.session_transaction() as s:
        s["csrf_conta"] = "tok"
    mod.post(f"/moderacao/barraca/{ponto['id']}/restaurar", data={"csrf": "tok"})
    assert [p["nome"] for p in visita.get("/pp-city/pontos.json").json["pontos"]] == ["Barraca do Zé"]
    # dono apaga o próprio ponto
    assert ze.post(f"/pp-city/pontos/{ponto['id']}/apagar", headers=token(ze)).status_code == 204
    assert visita.get("/pp-city/pontos.json").json["pontos"] == []


def test_limite_de_marcacoes_e_validacao(app):
    ze = pessoa(app, "Zé", "ze@e.com", passe=False)
    h = token(ze)
    assert ze.post("/pp-city/marcacoes", json={**MARCA, "whatsapp": "123"}, headers=h).json["erro"].startswith("WhatsApp")
    assert ze.post("/pp-city/marcacoes", json={**MARCA, "tipo": "xyz"}, headers=h).status_code == 400
    assert ze.post("/pp-city/marcacoes", json={**MARCA, "lat": -7.30}, headers=h).status_code == 400
    for i in range(5):
        assert ze.post("/pp-city/marcacoes", json={**MARCA, "nome": f"Ponto {i}", "tipo": "banheiro"}, headers=h).status_code == 201
    r = ze.post("/pp-city/marcacoes", json=MARCA, headers=h)
    assert r.status_code == 400 and "até 5 pontos" in r.json["erro"]
