import re

import pytest

from app import create_app, enquetes
from app.db import get_db
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "db.sqlite"),
                       "SECRET_KEY": "t", "MODERACAO_CHAVE": "teste-enquetes"})


def agendar_presenca(app):
    with app.app_context():
        db = get_db()
        eid = db.execute(
            """INSERT INTO enquetes_inicio (atracao, pergunta, tipo, opcoes, inicio, fim)
               VALUES ('Quadrilha junina', 'Tu vai pro PP hoje?', 'presenca', '[]',
                       '2000-01-01 00:00:00', '2999-01-01 00:00:00')""").lastrowid
        db.commit()
    return f"inicio-{eid}"


def pagina(cliente, rota="/"):
    return cliente.get(rota).get_data(as_text=True)


def test_painel_agenda_enquete_com_votos_reais(app, monkeypatch):
    painel = "/moderacao/enquetes"
    visita = app.test_client()
    assert visita.get(painel).status_code == 404
    assert visita.post(painel, data={"atracao": "Teste"}).status_code == 404
    mod = pessoa(app, "Mod", "mod@e.com", passe=False)
    mod.post("/moderacao/entrar", data={"chave": "teste-enquetes"})
    assert "Hoje no PP" in pagina(mod, "/moderacao")
    csrf = re.search(r'name="csrf" value="([^"]+)"', pagina(mod, painel)).group(1)

    dados = {"csrf": csrf, "atracao": "Show de teste", "pergunta": "O que tu achou do show?",
             "detalhes": "Sexta 19h · Palco principal", "tipo": "opiniao", "opcoes": "Arrasou\nCurti\nEsperava mais",
             "inicio": "2027-06-24T20:00", "fim": "2027-06-24T23:00", "publicada": "sim"}
    assert mod.post(painel, data={**dados, "csrf": ""}).status_code == 400
    resposta = mod.post(painel, data={**dados, "fim": dados["inicio"]})
    assert "encerramento depois do início" in resposta.get_data(as_text=True)
    assert mod.post(painel, data=dados).status_code == 302

    monkeypatch.setattr(enquetes, "agora", lambda: "2027-06-24 22:59:59")
    assert 'id="enquete-inicio"' not in pagina(visita)
    voto = "/resenha/enquete/inicio-1/votar"
    assert visita.post(voto, data={"opcao": "0", "versao": "1"}).location.startswith("/entrar")  # votar pede conta
    visita.post("/entrar/demo", data={"nome": "Vi", "email": "vi@e.com"})
    assert visita.post(voto, data={"opcao": "0", "versao": "1"}).status_code == 404
    monkeypatch.setattr(enquetes, "agora", lambda: "2027-06-24 23:00:00")
    inicial = pagina(visita)
    assert "Show de teste" in inicial and "Sexta 19h" in inicial and "0 votos" in inicial
    assert "Check-in da noite" not in inicial
    assert mod.post(painel + "/1", data={**dados, "pergunta": "Qual tua nota pro show?", "versao": "1"}).status_code == 302
    assert visita.post(voto, data={"opcao": "0", "versao": "1"}).status_code == 302
    assert "0 votos" in pagina(visita)
    assert visita.post(voto, data={"opcao": "0", "versao": "2"}).status_code == 302
    assert "1 voto" in pagina(visita) and "100%" in pagina(visita)
    assert visita.post(voto, data={"opcao": "3", "versao": "2"}).status_code == 400
    assert visita.post(voto, data={"opcao": "1", "versao": "2"}).status_code == 302
    assert "1 voto" in pagina(visita)
    bloqueado = mod.post(painel + "/1", data={**dados, "pergunta": "Qual tua nota pro show?", "versao": "2", "opcoes": "Sim\nNão"})
    assert "precisa manter a atração, a pergunta, o tipo e as opções" in bloqueado.get_data(as_text=True)
    monkeypatch.setattr(enquetes, "agora", lambda: "2027-06-25 02:00:00")
    assert 'id="enquete-inicio"' not in pagina(visita)
    assert visita.post(voto, data={"opcao": "0", "versao": "2"}).status_code == 404
