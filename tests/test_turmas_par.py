from tests.banco import executar
import pytest

from app import create_app
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def html(c, url):
    return c.get(url).get_data(as_text=True)


def criar_turma(c, nome="Galera de Natal", acesso="aberta", perguntas=()):
    r = c.post("/bora-junto/criar", data={"nome": nome, "quando": "Sábado 21h", "onde": "Pirâmide",
                                          "acesso": acesso, "pergunta": list(perguntas)})
    return int(r.headers["Location"].rstrip("/").split("/")[-1])


# ------------------------------------------------------------------ Meu par
def test_meu_par_mostra_pessoas_reais_compativeis(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    bia.post("/meu-par/interesses", data={"interesse": ["Curtir os shows", "Encontrar um xodó"]})
    cris.post("/meu-par/interesses", data={"interesse": ["Conhecer Campina Grande"]})
    ana.post("/meu-par/interesses", data={"interesse": ["Curtir os shows"]})
    pagina = html(ana, "/meu-par?modo=lista")
    # quem tem mais em comum vem primeiro na fila
    assert "Bia, " in pagina and "100%" in pagina and f"/meu-par/{bia.uid}/interesse" in pagina
    assert pagina.index(f"par-{bia.uid}") < pagina.index(f"par-{cris.uid}")


def test_meu_par_sem_passe_nao_vaza_nome_real(app):
    bia = pessoa(app, "Bianca Secreta", "bia@e.com")
    bia.post("/meu-par/interesses", data={"interesse": ["Curtir os shows"]})
    visitante = app.test_client()
    visitante.post("/meu-par/interesses", data={"interesse": ["Curtir os shows"]})
    pagina = html(visitante, "/meu-par")
    assert "Bianca Secreta" not in pagina and "na tua roda agora" in pagina
    assert bia.uid not in pagina


# ------------------------------------------------------------------ turmas
def test_turma_publica_mas_membros_e_chat_so_pra_quem_entra(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    gid = criar_turma(ana)
    ana.post(f"/bora-junto/{gid}/mensagem", data={"texto": "Encontro na pirâmide!"})
    # Bia vê a turma mas não o chat nem os membros
    fora = html(bia, f"/bora-junto/{gid}")
    assert "Galera de Natal" in fora and "Sábado 21h" in fora and "Encontro na pirâmide" not in fora
    assert bia.get(f"/bora-junto/{gid}/novas").status_code == 404
    assert bia.post(f"/bora-junto/{gid}/mensagem", data={"texto": "x"}).status_code == 404
    # visitante sem conta é mandado pro login
    anon = app.test_client()
    assert "Entra na tua conta pra participar" in html(anon, f"/bora-junto/{gid}")
    # Bia entra
    bia.post(f"/bora-junto/{gid}/entrar")
    dentro = html(bia, f"/bora-junto/{gid}")
    assert "Ana" in dentro and "criou a turma" in dentro
    assert "Encontro na pirâmide" in html(bia, f"/bora-junto/{gid}?aba=chat&tema=0")
    bia.post(f"/bora-junto/{gid}/mensagem", data={"texto": "<script>oi</script>"})
    novas = ana.get(f"/bora-junto/{gid}/novas?depois=1").get_json()["mensagens"]
    assert novas[0]["nome"] == "Bia" and novas[0]["texto"] == "<script>oi</script>"
    assert "&lt;script&gt;oi" in html(ana, f"/bora-junto/{gid}?aba=chat&tema=0")


def test_criador_remove_e_removido_nao_volta(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    gid = criar_turma(ana)
    bia.post(f"/bora-junto/{gid}/entrar")
    # só quem criou remove
    assert bia.post(f"/bora-junto/{gid}/remover/{ana.uid}").status_code == 403
    ana.post(f"/bora-junto/{gid}/remover/{bia.uid}")
    assert bia.get(f"/bora-junto/{gid}/novas").status_code == 404
    r = bia.post(f"/bora-junto/{gid}/entrar", follow_redirects=True)
    assert "não pode entrar" in r.get_data(as_text=True)


def test_denunciar_mensagem_esconde_autor(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    chato = pessoa(app, "Chato", "chato@e.com")
    gid = criar_turma(ana)
    chato.post(f"/bora-junto/{gid}/entrar")
    chato.post(f"/bora-junto/{gid}/mensagem", data={"texto": "msg ofensiva"})
    mid = chato.get(f"/bora-junto/{gid}/novas").get_json()["mensagens"][0]["id"]
    assert chato.post(f"/bora-junto/mensagem/{mid}/denunciar", data={"motivo": "spam"}).status_code == 404  # a própria
    r = ana.post(f"/bora-junto/mensagem/{mid}/denunciar", data={"motivo": "assedio"}, follow_redirects=True)
    assert "Denúncia enviada" in r.get_data(as_text=True)
    assert "msg ofensiva" not in html(ana, f"/bora-junto/{gid}")


def test_sair_da_turma(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    gid = criar_turma(ana)
    bia.post(f"/bora-junto/{gid}/entrar")
    bia.post(f"/bora-junto/{gid}/entrar")  # de novo = sair
    assert "Bora entrar?" in html(bia, f"/bora-junto/{gid}")
    # quem criou não sai
    r = ana.post(f"/bora-junto/{gid}/entrar", follow_redirects=True)
    assert "não pode sair" in r.get_data(as_text=True)


# ------------------------------------------------------------------ turmas com aprovação
def test_turma_com_aprovacao_e_questionario(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia Pedinte", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    gid = criar_turma(ana, "Forró raiz", "aprovacao", ["De onde tu é?", "Vai em quais dias?", ""])
    assert "Com aprovação" in html(bia, "/bora-junto")
    # entrar direto não funciona: leva pro questionário
    r = bia.post(f"/bora-junto/{gid}/entrar")
    assert r.headers["Location"].endswith(f"/bora-junto/{gid}/pedir")
    form = html(bia, f"/bora-junto/{gid}/pedir")
    assert "De onde tu é?" in form and "Vai em quais dias?" in form and "resposta_2" not in form
    # sem responder tudo não envia
    r = bia.post(f"/bora-junto/{gid}/pedir", data={"resposta_0": "Recife"}, follow_redirects=True)
    assert "Responde todas" in r.get_data(as_text=True)
    bia.post(f"/bora-junto/{gid}/pedir", data={"resposta_0": "Recife", "resposta_1": "Sexta e sábado"})
    assert "Pedido enviado" in html(bia, f"/bora-junto/{gid}")
    assert bia.get(f"/bora-junto/{gid}/novas").status_code == 404  # ainda não é membro
    # a admin vê perfil e respostas; o sino avisa
    pagina = html(ana, f"/bora-junto/{gid}")
    assert "Pedidos pra entrar" in pagina and "Bia Pedinte" in pagina and "Sexta e sábado" in pagina
    assert '<b class="badge">1</b>' in html(ana, "/")
    # quem não é admin não decide nem vê as respostas
    criar_turma(cris, "Outra")
    pid = int(__import__("re").search(r"/pedido/(\d+)/aprovar", pagina).group(1))
    assert cris.post(f"/bora-junto/{gid}/pedido/{pid}/aprovar").status_code == 403
    ana.post(f"/bora-junto/{gid}/pedido/{pid}/aprovar")
    assert "Conversa da turma" in html(bia, f"/bora-junto/{gid}?aba=chat")
    assert '<b class="badge">' not in html(ana, "/")


def test_recusado_espera_24h(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    gid = criar_turma(ana, "Seleta", "aprovacao")
    bia.post(f"/bora-junto/{gid}/pedir")  # sem perguntas: só manda
    pid = int(__import__("re").search(r"/pedido/(\d+)/recusar", html(ana, f"/bora-junto/{gid}")).group(1))
    ana.post(f"/bora-junto/{gid}/pedido/{pid}/recusar")
    assert "Pedido não aprovado" in html(bia, f"/bora-junto/{gid}")
    r = bia.post(f"/bora-junto/{gid}/pedir", follow_redirects=True)
    assert "24h" in r.get_data(as_text=True)
    executar(app, "UPDATE grupo_pedidos SET decidido_em = '2000-01-01 00:00:00'")
    assert "Pedir pra entrar" in html(bia, f"/bora-junto/{gid}")


def test_admins_promovidos_e_limites(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    gid = criar_turma(ana)
    bia.post(f"/bora-junto/{gid}/entrar"); cris.post(f"/bora-junto/{gid}/entrar")
    # só quem criou promove
    assert bia.post(f"/bora-junto/{gid}/admin/{cris.uid}").status_code == 403
    ana.post(f"/bora-junto/{gid}/admin/{bia.uid}")
    assert "admin</span>" in html(cris, f"/bora-junto/{gid}")
    # admin remove membro comum, mas não quem criou nem outro admin
    assert bia.post(f"/bora-junto/{gid}/remover/{ana.uid}").status_code == 403
    bia.post(f"/bora-junto/{gid}/remover/{cris.uid}")
    assert cris.get(f"/bora-junto/{gid}/novas").status_code == 404


def test_descricao_da_turma_tem_limite_de_100_caracteres(tmp_path):
    from app import create_app
    from app.db import get_db
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"), "SECRET_KEY": "t"})
    c = app.test_client()
    c.post("/entrar/demo", data={"nome": "Ana", "email": "ana@e.com"})
    c.post("/perfil", data={"nome": "Ana", "nascimento": "1996-06-24", "cidade": "Recife – PE"})
    r = c.post("/passe/comprar", data={"aceite": "sim"})
    c.post(r.headers["Location"] + "/simular")
    c.post("/bora-junto/criar", data={"nome": "Turma longa", "descricao": "forró   " * 40, "acesso": "aberta"})
    with app.app_context():
        d = get_db().execute("SELECT descricao FROM grupos WHERE nome = 'Turma longa'").fetchone()[0]
    assert len(d) == 100 and "  " not in d
    assert 'maxlength="100"' in c.get("/bora-junto").get_data(as_text=True)
