import re
import sqlite3

import pytest

from app import create_app
from tests.test_cartas import pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def conta(app, nome, email):
    """Conta logada sem Passe (postar é de graça)."""
    return pessoa(app, nome, email, passe=False)


def html(c, url="/resenha"):
    return c.get(url).get_data(as_text=True)


def postar(c, tipo="resenha", texto="O PP tá lotado hoje!"):
    return c.post("/resenha/postar", data={"tipo": tipo, "texto": texto}, follow_redirects=True)


def ids_posts(pagina):
    return [int(x) for x in re.findall(r'id="post-(\d+)"', pagina)]


def test_visitante_ve_mas_nao_posta(app):
    ana = conta(app, "Ana", "ana@e.com")
    postar(ana, texto="Fila enorme no milho")
    anon = app.test_client()
    pagina = html(anon)
    assert "Fila enorme no milho" in pagina and "Entra na tua conta pra postar" in pagina
    assert 'id="form-post"' not in pagina
    assert "/entrar" in anon.post("/resenha/postar", data={"tipo": "resenha", "texto": "oi oi"}).headers["Location"]


def test_postar_curtir_comentar(app):
    ana = conta(app, "Ana", "ana@e.com")
    bia = conta(app, "Bia", "bia@e.com")
    r = postar(ana, "agora", "Show do palco principal lotado")
    assert "Some sozinho em 4 horas" in r.get_data(as_text=True)
    pid = ids_posts(html(bia))[0]
    bia.post(f"/resenha/post/{pid}/curtir")
    assert 'aria-pressed="true"' in html(bia)
    bia.post(f"/resenha/post/{pid}/comentar", data={"texto": "Tô chegando! <b>"})
    pagina = html(ana, f"/resenha/post/{pid}")
    assert "Tô chegando! &lt;b&gt;" in pagina and "Bia" in pagina
    bia.post(f"/resenha/post/{pid}/curtir")  # descurtir
    assert 'aria-pressed="true"' not in html(bia)


def test_confissao_e_anonima(app):
    ana = conta(app, "Ana Secreta", "ana@e.com")
    bia = conta(app, "Bia", "bia@e.com")
    r = postar(ana, "confissao", "Fui 30 dias seguidos e menti pra mãe")
    assert "Ninguém vê que foi tu" in r.get_data(as_text=True)
    pagina = html(bia)
    card = pagina.split('class="cartao post tipo-confissao"')[1].split("</article>")[0]
    assert "Anônimo(a)" in card and "Ana Secreta" not in card
    assert "(tu, anônimo pros outros)" in html(ana)


def test_acontecendo_agora_expira(app, tmp_path):
    ana = conta(app, "Ana", "ana@e.com")
    postar(ana, "agora", "Chuva chegando no PP")
    pid = ids_posts(html(ana))[0]
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute("UPDATE posts SET expira_em = '2000-01-01 00:00:00' WHERE id = ?", (pid,)); con.commit(); con.close()
    assert "Chuva chegando" not in html(ana)
    assert ana.get(f"/resenha/post/{pid}").status_code == 404


def test_filtros(app):
    ana = conta(app, "Ana", "ana@e.com")
    postar(ana, "achados", "Perdi uma carteira perto da pirâmide")
    postar(ana, "look", "Gibão de couro com fita")
    assert "carteira" in html(ana, "/resenha?filtro=achados") and "Gibão" not in html(ana, "/resenha?filtro=achados")
    assert "Gibão" in html(ana, "/resenha?filtro=curtidos")
    assert html(ana, "/resenha?filtro=invalido")  # cai no padrão


def test_validacoes_e_limite(app, monkeypatch):
    from app import feed
    ana = conta(app, "Ana", "ana@e.com")
    assert "Escolhe o tipo" in ana.post("/resenha/postar", data={"tipo": "x", "texto": "oi oi"}, follow_redirects=True).get_data(as_text=True)
    assert "mais" in postar(ana, texto="oi").get_data(as_text=True)
    monkeypatch.setattr(feed, "POSTS_POR_HORA", 2)
    postar(ana, texto="primeiro post"); postar(ana, texto="segundo post")
    assert "limite" in postar(ana, texto="quatro cinco").get_data(as_text=True)


def test_apagar_so_o_proprio(app):
    ana = conta(app, "Ana", "ana@e.com")
    bia = conta(app, "Bia", "bia@e.com")
    postar(ana, texto="post da Ana aqui")
    pid = ids_posts(html(ana))[0]
    assert bia.post(f"/resenha/post/{pid}/apagar").status_code == 404
    ana.post(f"/resenha/post/{pid}/apagar")
    assert "post da Ana aqui" not in html(bia)


def test_tres_denuncias_escondem_e_denunciante_nao_ve_mais(app):
    chato = conta(app, "Chato", "chato@e.com")
    postar(chato, texto="conteúdo que expõe alguém")
    pid = ids_posts(html(chato))[0]
    juizes = [conta(app, f"J{i}", f"j{i}@e.com") for i in range(3)]
    obs = conta(app, "Obs", "obs@e.com")
    assert chato.post(f"/resenha/post/{pid}/denunciar", data={"motivo": "spam"}).status_code == 404  # o próprio
    for i, j in enumerate(juizes):
        j.post(f"/resenha/post/{pid}/denunciar", data={"motivo": "outro"})
        assert "expõe alguém" not in html(j)  # bloqueou o autor
        if i < 2:
            assert "expõe alguém" in html(obs)
    assert "expõe alguém" not in html(obs)  # escondido após 3 denúncias


def test_bloqueio_esconde_posts(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    postar(bia, texto="post da Bia aqui")
    ana.post("/correio/enviar", data={"destino": f"u:{bia.uid}", "mensagem": "Oi!"})
    cid = int(re.search(r"/carta/(\d+)/responder", html(bia, "/correio")).group(1))
    bia.post(f"/carta/{cid}/bloquear")
    assert "post da Bia aqui" not in html(ana)


def test_apagar_conta_remove_posts(app):
    ana = conta(app, "Ana", "ana@e.com")
    postar(ana, texto="vou sumir daqui")
    ana.post("/perfil/apagar", data={"confirmo": "APAGAR"})
    assert "vou sumir daqui" not in html(app.test_client())
