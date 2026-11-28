import re
import sqlite3

import pytest

from app import create_app
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def html(c, url="/meu-par"):
    return c.get(url).get_data(as_text=True)


def test_so_aparece_quem_ativa_e_aceita_regras(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    oculta = pessoa(app, "Oculta", "oc@e.com", ativar_par=False)
    assert "Oculta" not in html(ana) and "Oculta" not in html(ana, "/correio")
    assert "Aparecer no Meu par" in html(oculta)
    # quem não ativou não manda correio nem interesse
    r = oculta.post("/correio/enviar", data={"destino": f"u:{ana.uid}", "mensagem": "Oi!"}, follow_redirects=True)
    assert "Ativa teu Meu par" in r.get_data(as_text=True)
    # ativar exige aceite das regras e pelo menos um objetivo
    r = oculta.post("/meu-par/ativar", data={"objetivo": ["xodo"]}, follow_redirects=True)
    assert "aceita as regras" in r.get_data(as_text=True)
    r = oculta.post("/meu-par/ativar", data={"aceite": "sim"}, follow_redirects=True)
    assert "pelo menos uma" in r.get_data(as_text=True)
    oculta.post("/meu-par/ativar", data={"objetivo": ["xodo"], "aceite": "sim"})
    assert "Oculta, " in html(ana) and "💘 Um xodó" in html(ana)
    # sair do Meu par some de novo
    oculta.post("/meu-par/desativar")
    assert "Oculta" not in html(ana)


def test_tenho_interesse_mutuo_vira_match(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    r = ana.post(f"/meu-par/{bia.uid}/interesse", follow_redirects=True)
    assert "Interesse enviado" in r.get_data(as_text=True)
    # Bia não fica sabendo (nenhum correio nem aviso)
    assert "Ana" not in html(bia, "/correio").split("Quem vai pro PP")[0]
    r = bia.post(f"/meu-par/{ana.uid}/interesse")
    assert "/conversa/" in r.headers["Location"]
    cid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    assert "Ana" in html(bia, f"/conversa/{cid}") and "Bia" in html(ana, f"/conversa/{cid}")
    assert "Vocês deram match" in html(ana)


def test_interesse_com_correio_pendente_vira_match_na_mesma_conversa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    ana.post("/correio/enviar", data={"destino": f"u:{bia.uid}", "mensagem": "Bora dançar?"})
    ana.post(f"/meu-par/{bia.uid}/interesse")
    r = bia.post(f"/meu-par/{ana.uid}/interesse")
    cid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    assert "Bora dançar?" in html(ana, f"/conversa/{cid}")


def test_agora_nao_e_filtros(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com", nascimento="1980-01-01")
    cris.post("/meu-par/ativar", data={"objetivo": ["resenha"]})
    assert "Cris, " in html(ana, "/meu-par?objetivo=resenha") and "Bia, " not in html(ana, "/meu-par?objetivo=resenha")
    # idade e cidade são preferências salvas no perfil
    ana.post("/perfil", data={"nome": "Ana", "com_preferencias": "1", "pref_idade_min": "20", "pref_idade_max": "35"})
    pagina = html(ana)
    assert "Cris, " not in pagina and "Bia, " in pagina and "Mostrando 20 a 35 anos" in pagina
    assert 'value="35"' in html(ana, "/perfil/editar")
    ana.post("/perfil", data={"nome": "Ana", "com_preferencias": "1", "pref_cidade": "Natal"})
    assert "Bia, " not in html(ana) and "Mostrando 18 a 99 anos • Natal" in html(ana)
    ana.post("/perfil", data={"nome": "Ana", "com_preferencias": "1"})
    ana.post(f"/meu-par/{bia.uid}/dispensar")
    assert "Bia, " not in html(ana)


def test_conversa_bloqueia_contato_no_comeco_e_avisa_dinheiro(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    ana.post(f"/meu-par/{bia.uid}/interesse")
    cid = int(bia.post(f"/meu-par/{ana.uid}/interesse").headers["Location"].rstrip("/").split("/")[-1])
    r = ana.post(f"/conversa/{cid}", data={"texto": "me chama no zap 83 99999-1234"}, headers={"Accept": "application/json"})
    assert r.status_code == 400 and "10 mensagens" in r.get_json()["erro"]
    ana.post(f"/conversa/{cid}", data={"texto": "perdi a carteira, me manda um pix de 50?"})
    msgs = bia.get(f"/conversa/{cid}/novas?depois=0").get_json()["mensagens"]
    assert msgs[-1]["alerta"] == "dinheiro"
    assert "nunca mande dinheiro" in html(bia, f"/conversa/{cid}")
    # quem mandou não vê o próprio aviso
    assert ana.get(f"/conversa/{cid}/novas?depois=0").get_json()["mensagens"][-1]["alerta"] is None
    # depois de 10 mensagens, contato liberado
    for i in range(10):
        (ana if i % 2 else bia).post(f"/conversa/{cid}", data={"texto": f"mensagem {i}"})
    r = ana.post(f"/conversa/{cid}", data={"texto": "meu insta é @ana.pp"}, headers={"Accept": "application/json"})
    assert r.status_code == 200


def test_correio_nao_aceita_link_nem_telefone(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    r = ana.post("/correio/enviar", data={"destino": f"u:{bia.uid}", "mensagem_livre": "me add no insta @ana"},
                 follow_redirects=True)
    assert "não pode ter link" in r.get_data(as_text=True)


def test_denuncia_de_dinheiro_suspende_na_hora(app):
    golpista = pessoa(app, "Golpista", "g@e.com")
    vitima = pessoa(app, "Vitima", "v@e.com")
    obs = pessoa(app, "Obs", "o@e.com")
    golpista.post("/correio/enviar", data={"destino": f"u:{vitima.uid}", "mensagem": "Oi!"})
    cid = int(re.search(r"/carta/(\d+)/responder", html(vitima, "/correio")).group(1))
    vitima.post(f"/carta/{cid}/denunciar", data={"motivo": "dinheiro"})
    assert "Golpista" not in html(obs)  # some das listas na hora
    r = golpista.post(f"/meu-par/{obs.uid}/interesse", follow_redirects=True)
    assert "em revisão" in r.get_data(as_text=True)  # parte social pausada


def test_conta_nova_tem_limite_menor(app, monkeypatch):
    from app import cartas
    monkeypatch.setattr(cartas, "LIMITE_INTERESSES_DIA_CONTA_NOVA", 1)
    ana = pessoa(app, "Ana", "ana@e.com")
    outros = [pessoa(app, f"P{i}", f"p{i}@e.com") for i in range(2)]
    ana.post(f"/meu-par/{outros[0].uid}/interesse")
    r = ana.post(f"/meu-par/{outros[1].uid}/interesse", follow_redirects=True)
    assert "Limite de 1" in r.get_data(as_text=True)
    # conta antiga: limite normal
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute("UPDATE usuarios SET criado_em = '2000-01-01 00:00:00' WHERE id = ?", (ana.uid,)); con.commit(); con.close()
    r = ana.post(f"/meu-par/{outros[1].uid}/interesse", follow_redirects=True)
    assert "Interesse enviado" in r.get_data(as_text=True)


def test_grupo_avisa_dinheiro(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    r = ana.post("/bora-junto/criar", data={"nome": "Turma", "acesso": "aberta"})
    gid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    bia.post(f"/bora-junto/{gid}/entrar")
    bia.post(f"/bora-junto/{gid}/mensagem", data={"texto": "vendo abadá do camarote, chama"})
    assert "nunca mande dinheiro" in html(ana, f"/bora-junto/{gid}")
