import re
from io import BytesIO

from PIL import Image
import sqlite3

import pytest

from app import create_app
from tests.test_cartas import mandar, pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def conta(app, nome, email, passe=True):
    """Conta logada, 18+ e (por padrão) com Passe: o feed é do Passe."""
    return pessoa(app, nome, email, passe=passe)


def html(c, url="/resenha"):
    return c.get(url).get_data(as_text=True)


def postar(c, tipo="resenha", texto="O PP tá lotado hoje!"):
    return c.post("/resenha/postar", data={"tipo": tipo, "texto": texto}, follow_redirects=True)


def publicar_look(c, legenda=""):
    arquivo = BytesIO()
    Image.new("RGB", (50, 80), "purple").save(arquivo, format="PNG")
    arquivo.seek(0)
    return c.post("/resenha/postar", data={"tipo": "look", "texto": legenda, "foto": (arquivo, "look.png")})


def ids_posts(pagina):
    return [int(x) for x in re.findall(r'id="post-(\d+)"', pagina)]


def test_sem_passe_le_e_escreve_antes_de_postar(app):
    ana = conta(app, "Ana", "ana@e.com")
    for n in range(5):
        postar(ana, texto=f"post numero {n} do PP")
    sem = conta(app, "Sem", "sem@e.com", passe=False)
    anon = app.test_client()
    for c in (sem, anon):
        pagina = html(c)
        assert len(ids_posts(pagina)) == 5 and "post numero 4" in pagina
        assert "R$ 14,90" in pagina and 'id="form-post"' in pagina
        assert "Participa com o Passe do PP" not in pagina
    envio = {"tipo": "resenha", "texto": "Meu primeiro rascunho"}
    assert anon.post("/resenha/postar", data=envio).location.startswith("/entrar?")
    assert sem.post("/resenha/postar", data=envio, follow_redirects=True).request.path == "/passe"
    assert len(ids_posts(html(ana))) == 5
    pid = ids_posts(html(ana))[0]
    assert sem.post(f"/resenha/post/{pid}/curtir").headers["Location"].endswith("/passe")
    assert sem.post(f"/resenha/post/{pid}/comentar", data={"texto": "x"}).headers["Location"].endswith("/passe")
    assert sem.get(f"/resenha/post/{pid}").headers["Location"].endswith("/passe")
    assert "/entrar" in anon.get(f"/resenha/post/{pid}").headers["Location"]
    # com Passe vê tudo
    assert len(ids_posts(html(ana))) == 5 and "Tem mais" not in html(ana)


def test_resenha_e_so_o_feed(app):
    pagina = html(app.test_client())
    assert "Do Tu vai?" not in pagina and "Tu vai? • Meme" not in pagina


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
    publicar_look(ana, "Gibão de couro com fita")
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
    mandar(ana, bia, "Oi!")
    cid = int(re.search(r"/carta/(\d+)/responder", html(bia, "/correio")).group(1))
    bia.post(f"/carta/{cid}/bloquear")
    assert "post da Bia aqui" not in html(ana)


def test_apagar_conta_remove_posts(app):
    ana = conta(app, "Ana", "ana@e.com")
    postar(ana, texto="vou sumir daqui")
    ana.post("/perfil/apagar", data={"confirmo": "APAGAR"})
    assert "vou sumir daqui" not in html(app.test_client())


def test_look_foto_reacoes_e_ordem(app):
    ana = conta(app, "Ana", "ana@e.com")
    bia = conta(app, "Bia", "bia@e.com")
    url = "/resenha?filtro=look"
    assert "Escolhe uma foto" in postar(ana, "look", "Só legenda").get_data(as_text=True)
    assert not ids_posts(html(ana, url))
    assert publicar_look(ana).location.endswith("filtro=look")
    publicar_look(bia, "Meu chapéu")
    recente, antigo = ids_posts(html(bia, url))
    foto = f"/resenha/post/{antigo}/foto"
    assert foto in html(bia, url)
    resposta = bia.get(foto)
    assert resposta.mimetype == "image/jpeg" and Image.open(BytesIO(resposta.data)).size == (50, 80)
    assert resposta.cache_control.no_store
    assert app.test_client().get(foto).status_code == 200
    assert conta(app, "Sem", "sem@e.com", passe=False).get(foto).status_code == 200
    reagir = f"/resenha/post/{antigo}/curtir"
    bia.post(reagir, data={"reacao": "fogo"})
    assert ids_posts(html(bia, url)) == [antigo, recente]
    bia.post(reagir, data={"reacao": "aplauso"})
    pagina = html(ana, f"/resenha/post/{antigo}")
    assert 'aria-label="Aplausos (1)"' in pagina and 'aria-label="Arrasou (0)"' in pagina
    bia.post(reagir, data={"reacao": "aplauso"})
    assert ids_posts(html(bia, url)) == [recente, antigo]
    bia.post(f"/resenha/post/{antigo}/denunciar", data={"motivo": "outro"})
    assert bia.get(foto).status_code == 404
    ana.post(f"/resenha/post/{antigo}/apagar")
    assert ana.get(foto).status_code == 404


def test_cadastro_pix_volta_aos_looks(app):
    from html import unescape
    c = app.test_client()
    url = "/resenha?filtro=look"
    assert 'id="form-post"' in html(c, url)
    entrada = c.post("/resenha/postar", data={"tipo": "look", "texto": "Meu chapéu de palha"}).location
    assert entrada.startswith("/entrar?")
    def proximo(pagina):
        return unescape(re.search(r'name="proximo" value="([^"]+)"', pagina).group(1))
    cadastro = c.post("/entrar/demo", data={"nome": "Lu", "email": "lu@pp.com",
                                            "proximo": proximo(html(c, entrada))}, follow_redirects=True)
    editar = cadastro.get_data(as_text=True)
    compra = c.post("/perfil", data={"nome": "Lu", "nascimento": "1996-06-24", "proximo": proximo(editar)},
                    follow_redirects=True)
    assert 'name="resenha" value="look"' in compra.get_data(as_text=True)
    pix = c.post("/passe/comprar", data={"resenha": "look", "aceite": "sim"}).location
    assert not ids_posts(html(c, url))
    galeria = c.post(pix + "/simular", follow_redirects=True)
    assert galeria.request.full_path == url
    assert "Meu chapéu de palha</textarea>" in galeria.get_data(as_text=True)
    assert not ids_posts(html(c, url))
    publicar_look(c, "Meu chapéu de palha")
    assert "Meu chapéu de palha</textarea>" not in html(c, url)


def test_legenda_curta_no_feed_e_inteira_no_post(app):
    ana = conta(app, "Ana", "ana@e.com")
    bia = conta(app, "Bia", "bia@e.com")
    url = "/resenha?filtro=look"
    assert 'id="texto-post" maxlength="80"' in html(ana, url)
    publicar_look(ana, "x" * 81)
    assert not ids_posts(html(bia, url))
    legenda = "x" * 80
    publicar_look(ana, legenda)
    pagina = html(bia, url)
    assert f'class="post-texto legenda-look">{legenda}</p>' in pagina
    detalhe = html(bia, f"/resenha/post/{ids_posts(pagina)[0]}")
    assert f'class="post-texto">{legenda}</p>' in detalhe

def test_post_anterior_ao_feed_publico_continua_com_passe(app):
    ana = conta(app, "Ana", "ana@e.com")
    publicar_look(ana, "Foto da época do Passe")
    pid = ids_posts(html(ana))[0]
    with sqlite3.connect(app.config["DATABASE"]) as db:
        db.execute("UPDATE posts SET publico = 0 WHERE id = ?", (pid,))
    visita = app.test_client()
    for url in ["/", "/resenha", "/resenha?filtro=look"]:
        assert "Foto da época do Passe" not in html(visita, url)
        assert "Foto da época do Passe" in html(ana, url)
    assert visita.get(f"/resenha/post/{pid}/foto").status_code == 404
