import pytest

from app import create_app
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def html(c, url):
    return c.get(url).get_data(as_text=True)


def criar_turma(c, nome="Galera de Natal"):
    r = c.post("/bora-junto/criar", data={"nome": nome, "quando": "Sábado 21h", "onde": "Pirâmide"})
    return int(r.headers["Location"].rstrip("/").split("/")[-1])


# ------------------------------------------------------------------ Meu par
def test_meu_par_mostra_pessoas_reais_compativeis(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    bia.post("/meu-par/interesses", data={"interesse": ["Curtir os shows", "Encontrar um xodó"]})
    cris.post("/meu-par/interesses", data={"interesse": ["Conhecer Campina Grande"]})
    ana.post("/meu-par/interesses", data={"interesse": ["Curtir os shows"]})
    pagina = html(ana, "/meu-par")
    reais = pagina.split("Quem vai pro PP e combina contigo")[1].split("Perfis de demonstração")[0]
    assert "Bia," in reais and "100%" in reais and "Cris" not in reais
    assert f"u:{bia.uid}" in reais


def test_meu_par_sem_passe_nao_vaza_nome_real(app):
    bia = pessoa(app, "Bianca Secreta", "bia@e.com")
    bia.post("/meu-par/interesses", data={"interesse": ["Curtir os shows"]})
    visitante = app.test_client()
    visitante.post("/meu-par/interesses", data={"interesse": ["Curtir os shows"]})
    pagina = html(visitante, "/meu-par")
    assert "Bianca Secreta" not in pagina and "contigo!" in pagina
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
    assert "Encontro na pirâmide" in dentro and "Ana" in dentro and "criou a turma" in dentro
    bia.post(f"/bora-junto/{gid}/mensagem", data={"texto": "<script>oi</script>"})
    novas = ana.get(f"/bora-junto/{gid}/novas?depois=1").get_json()["mensagens"]
    assert novas[0]["nome"] == "Bia" and novas[0]["texto"] == "<script>oi</script>"
    assert "&lt;script&gt;oi" in html(ana, f"/bora-junto/{gid}")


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
    gid = criar_turma(ana)
    ana.post(f"/bora-junto/{gid}/entrar")
    assert "Bora entrar?" in html(ana, f"/bora-junto/{gid}")
