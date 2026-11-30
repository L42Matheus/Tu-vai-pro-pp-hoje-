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
    assert "Modo moderação" not in pagina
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
    assert ana.post(f"/pp-city/pontos/{ponto['id']}/apagar", headers=token(ana)).status_code == 404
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
