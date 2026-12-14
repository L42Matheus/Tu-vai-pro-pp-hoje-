from tests.banco import executar
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app import create_app
from tests.test_cartas import mandar, pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def html(c, url="/meu-par"):
    return c.get(url).get_data(as_text=True)


def conversa_id(c):
    return int(re.search(r"/conversa/(\d+)", html(c, "/conexoes")).group(1))


def fila(c, url="/meu-par"):
    """Nomes de quem aparece na lista do Meu par."""
    url = url + ("&" if "?" in url else "?") + "modo=lista"
    return re.findall(r'<b class="par-nome-mini">([^<,]+), \d+</b>', html(c, url))


def test_so_aparece_quem_ativa_e_aceita_regras(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    oculta = pessoa(app, "Oculta", "oc@e.com", ativar_par=False)
    assert "Oculta" not in fila(ana) and "Oculta" not in html(ana, "/correio")
    assert "Antes, confirma que é tu" in html(oculta)  # sem selfie aprovada, aparece a verificação
    # quem não ativou não manda correio nem interesse
    r = oculta.post("/correio/enviar", data={"destino": f"u:{ana.uid}", "mensagem": "Oi!"}, follow_redirects=True)
    assert "Ativa teu Meu par" in r.get_data(as_text=True)
    # ativar exige aceite das regras e pelo menos um objetivo
    r = oculta.post("/meu-par/ativar", data={"objetivo": ["xodo"]}, follow_redirects=True)
    assert "aceita as regras" in r.get_data(as_text=True)
    r = oculta.post("/meu-par/ativar", data={"aceite": "sim"}, follow_redirects=True)
    assert "pelo menos uma" in r.get_data(as_text=True)
    oculta.post("/meu-par/ativar", data={"objetivo": ["xodo"], "aceite": "sim"})
    assert "Oculta" in fila(ana)
    # sair do Meu par some de novo
    oculta.post("/meu-par/desativar")
    assert "Oculta" not in fila(ana)


def test_tenho_interesse_mutuo_vira_match(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    r = ana.post(f"/meu-par/{bia.uid}/interesse", follow_redirects=True)
    assert "Tu puxou pro forró" in r.get_data(as_text=True)
    # Bia não fica sabendo (nenhum correio nem aviso)
    assert "Ana" not in html(bia, "/correio").split("Quem vai pro PP")[0]
    r = bia.post(f"/meu-par/{ana.uid}/interesse")
    assert r.headers["Location"].endswith("/conexoes#conversas")
    cid = conversa_id(bia)
    assert "Ana" in html(bia, f"/conversa/{cid}") and "Bia" in html(ana, f"/conversa/{cid}")
    assert "Novo match" in html(ana, "/conexoes")
    assert "Bia" not in fila(ana)  # quem deu match sai da lista


def test_matches_simultaneos_com_seis_pessoas_e_busca_depois_do_match(app):
    ana, bia, cris, davi, eli, fabi = [pessoa(app, nome, f"{nome.lower()}@e.com")
                                      for nome in ("Ana", "Bia", "Cris", "Davi", "Eli", "Fabi")]
    pares = [(ana, bia), (cris, davi), (eli, fabi)]
    chamadas = pares + [(segundo, primeiro) for primeiro, segundo in pares]
    largada = Barrier(len(chamadas))

    def puxar(par):
        quem, outra = par
        largada.wait(timeout=10)
        return quem.post(f"/meu-par/{outra.uid}/interesse")

    with ThreadPoolExecutor(max_workers=len(chamadas)) as executor:
        respostas = list(executor.map(puxar, chamadas))
    destinos = [resposta.headers.get("Location", "") for resposta in respostas]
    assert sum(destino.endswith("/conexoes#conversas") for destino in destinos) == 3
    assert all(resposta.status_code == 302 for resposta in respostas)

    conversas = []
    for primeiro, segundo in pares:
        cid = conversa_id(primeiro)
        assert conversa_id(segundo) == cid
        assert html(primeiro, "/conexoes").count("/conversa/") == 1
        assert html(segundo, "/conexoes").count("/conversa/") == 1
        conversas.append(cid)
    assert len(set(conversas)) == 3

    chat_ana_bia = f"/conversa/{conversas[0]}"
    assert cris.get(chat_ana_bia).status_code == 404
    assert cris.post(chat_ana_bia, data={"texto": "Oi"}).status_code == 404
    assert sorted(fila(ana)) == ["Cris", "Davi", "Eli", "Fabi"]
    assert "Ana" in fila(cris)

    ana.post(f"/meu-par/{cris.uid}/interesse")
    assert cris.post(f"/meu-par/{ana.uid}/interesse").headers["Location"].endswith("/conexoes#conversas")
    chats_ana = set(re.findall(r"/conversa/\d+", html(ana, "/conexoes")))
    chats_cris = set(re.findall(r"/conversa/\d+", html(cris, "/conexoes")))
    assert len(chats_ana) == len(chats_cris) == 2
    assert len(chats_ana & chats_cris) == 1
    assert chat_ana_bia in chats_ana and chat_ana_bia not in chats_cris
    novo_chat = (chats_ana & chats_cris).pop()
    assert bia.get(novo_chat).status_code == 404

    for remetente, destinatario, chat, texto in (
        (ana, bia, chat_ana_bia, "Bora dançar no sábado?"),
        (cris, ana, novo_chat, "Vamos combinar perto do palco."),
        (ana, cris, novo_chat, "Pode ser!"),
    ):
        assert remetente.post(chat, data={"texto": texto}, headers={"Accept": "application/json"}).get_json() == {"ok": True}
        mensagens = destinatario.get(f"{chat}/novas?depois=0").get_json()["mensagens"]
        assert mensagens[-1]["texto"] == texto and not mensagens[-1]["minha"]


def test_interesse_com_correio_pendente_vira_match_na_mesma_conversa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    mandar(ana, bia, "Bora dançar?")
    ana.post(f"/meu-par/{bia.uid}/interesse")
    bia.post(f"/meu-par/{ana.uid}/interesse")
    cid = conversa_id(ana)
    assert "Bora dançar?" in html(ana, f"/conversa/{cid}")
    assert html(ana, "/conexoes").count("/conversa/") == 1  # um chat só


def test_anarrie_e_filtro_de_objetivo(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com", nascimento="1980-01-01")
    cris.post("/meu-par/ativar", data={"objetivo": ["xodo"]})
    assert fila(ana, "/meu-par?objetivo=xodo") == ["Cris"]
    assert sorted(fila(ana)) == ["Bia", "Cris"]
    # idade e cidade aparecem como informação do perfil
    assert "Recife – PE" in html(ana)
    ana.post(f"/meu-par/{bia.uid}/dispensar")
    assert fila(ana) == ["Cris"]
    ana.post(f"/meu-par/{cris.uid}/dispensar")
    pagina = html(ana)
    assert "Tu já viu todo mundo" in pagina and "Rever quem tu passou a vez (2)" in pagina
    ana.post("/meu-par/rever")
    assert sorted(fila(ana)) == ["Bia", "Cris"]


def test_correio_e_anavantu_viram_um_par_so(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    bia.post(f"/meu-par/{ana.uid}/interesse")  # Bia dá anavantu
    r = ana.post("/correio/enviar", data={"destino": f"u:{bia.uid}", "mensagem": "Contigo eu danço!", "voltar": "/meu-par"})
    ana.post(r.headers["Location"] + "/simular")  # o Pix aprovado forma o par
    cid = conversa_id(bia)
    assert "Contigo eu danço!" in html(bia, f"/conversa/{cid}")
    assert html(bia, "/conexoes").count("/conversa/") == 1
    assert '<b class="badge">1</b>' in html(bia, "/")  # par novo avisa no sino


def test_correio_rapido_do_cartao_volta_pra_fila(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    pagina = html(ana)
    assert "ou manda um correio elegante" in pagina and "Passa a vez" in pagina and "Puxar pro forró" in pagina
    assert "Fila do arrasta-pé (1)" in pagina and "1 de 1 na fila" in pagina
    r = ana.post("/correio/enviar", data={"destino": f"u:{bia.uid}", "mensagem": "Oi!", "voltar": "/meu-par"})
    recibo = ana.post(r.headers["Location"] + "/simular", follow_redirects=True)
    assert 'href="/meu-par">Voltar pra fila' in recibo.get_data(as_text=True)
    assert fila(ana) == []  # quem recebeu correio sai da lista


def test_conversa_bloqueia_contato_no_comeco_e_avisa_dinheiro(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    ana.post(f"/meu-par/{bia.uid}/interesse")
    bia.post(f"/meu-par/{ana.uid}/interesse")
    cid = conversa_id(ana)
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
    mandar(golpista, vitima, "Oi!")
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
    assert "Limite de 1 puxadas pro forró" in r.get_data(as_text=True)
    # conta antiga: limite normal
    executar(app, "UPDATE usuarios SET criado_em = '2000-01-01 00:00:00' WHERE id = ?", (ana.uid,))
    r = ana.post(f"/meu-par/{outros[1].uid}/interesse", follow_redirects=True)
    assert "Tu puxou pro forró" in r.get_data(as_text=True)


def test_grupo_avisa_dinheiro(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    r = ana.post("/bora-junto/criar", data={"nome": "Turma", "acesso": "aberta"})
    gid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    bia.post(f"/bora-junto/{gid}/entrar")
    bia.post(f"/bora-junto/{gid}/mensagem", data={"texto": "vendo abadá do camarote, chama"})
    assert "nunca mande dinheiro" in html(ana, f"/bora-junto/{gid}?aba=chat&tema=0")


def test_fila_mostra_um_por_vez_e_lista_mostra_todos(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    pessoa(app, "Bia", "bia@e.com")
    pessoa(app, "Cris", "cris@e.com")
    fila_html = html(ana)
    assert fila_html.count('class="cartao par-fila"') == 1 and "1 de 2 na fila" in fila_html
    assert html(ana, "/meu-par?modo=lista").count('class="cartao par-mini"') == 2
    # passar a vez na lista volta pra lista
    uid = re.search(r"/meu-par/([0-9a-f]+)/dispensar", html(ana, "/meu-par?modo=lista")).group(1)
    r = ana.post(f"/meu-par/{uid}/dispensar", data={"modo": "lista"})
    assert r.headers["Location"].endswith("modo=lista")


def test_selo_vai_pro_pp_hoje(app):
    from tests.test_enquetes import agendar_presenca
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    assert "Quer ir ao show" not in html(ana)
    eid = agendar_presenca(app)
    bia.post(f"/resenha/enquete/{eid}/votar", data={"opcao": "0", "versao": "1"})
    assert "🔥 Quer ir ao show" in html(ana)
