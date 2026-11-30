import re

import pytest

from app import create_app
from tests.test_cartas import mandar, pessoa


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                       "MODERACAO_CHAVE": "chave-de-teste"})


def html(c, url):
    return c.get(url).get_data(as_text=True)


def moderador(app):
    m = pessoa(app, "Mod", "mod@e.com", passe=False)
    m.post("/moderacao/entrar", data={"chave": "chave-de-teste"})
    return m


def golpe(app):
    """Golpista manda correio e é denunciado por pedir dinheiro."""
    gol = pessoa(app, "Golpista", "golpe@e.com")
    vit = pessoa(app, "Vitima", "vit@e.com")
    mandar(gol, vit, "Oi!")
    cid = int(re.search(r"/carta/(\d+)/responder", html(vit, "/correio")).group(1))
    vit.post(f"/carta/{cid}/responder", data={"acao": "retribuir"})
    gol.post(f"/conversa/{cid}", data={"texto": "me empresta 50 no pix?"})
    vit.post(f"/carta/{cid}/denunciar", data={"motivo": "dinheiro", "detalhe": "pediu pix"})
    return gol, vit


def test_painel_escondido_para_quem_nao_e_moderador(app):
    comum = pessoa(app, "Comum", "c@e.com")
    assert comum.get("/moderacao").status_code == 404
    assert comum.post("/moderacao/entrar", data={"chave": "errada"}).status_code == 200
    assert comum.get("/moderacao").status_code == 404
    assert app.test_client().get("/moderacao/entrar").status_code == 404  # visitante


def test_mensagem_de_contato_fica_na_caixa_da_equipe(app):
    visitante = app.test_client()
    explorar = html(visitante, "/explorar")
    assert "Passaporte junino" in explorar and 'href="/passaporte"' not in explorar
    assert "Bora, guia!" in explorar and 'href="/guia"' not in explorar
    assert 'href="/sobre"' in explorar and 'href="/contato"' in explorar
    assert visitante.get("/sobre").status_code == visitante.get("/status").status_code == 200

    formulario = html(visitante, "/contato")
    csrf = re.search(r'name="csrf" value="([^"]+)"', formulario).group(1)
    mensagem = "O mapa ficou em branco quando abri a tela."
    dados = {"assunto": "bug", "mensagem": mensagem, "email": "retorno@example.com"}
    assert visitante.post("/contato", data=dados).status_code == 400
    dados["csrf"] = csrf
    assert visitante.post("/contato", data={**dados, "email": "email-invalido"}).status_code == 400
    resposta = visitante.post("/contato", data=dados, follow_redirects=True)
    assert resposta.status_code == 200 and "Mensagem recebida" in resposta.get_data(as_text=True)
    assert visitante.get("/moderacao/contatos").status_code == 404

    equipe = moderador(app)
    assert 'href="/moderacao/contatos"' in html(equipe, "/moderacao")
    caixa = html(equipe, "/moderacao/contatos")
    assert caixa.count(mensagem) == 1
    assert "Bug ou problema no app" in caixa and "retorno@example.com" in caixa


def test_moderador_por_email_google(tmp_path):
    from tests.test_auth import GoogleFalso, login_google
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                      "MODERADORES": "Lu@Gmail.com, outro@x.com"})
    app.extensions["google"] = GoogleFalso()
    c = app.test_client()
    login_google(c)
    assert c.get("/moderacao").status_code == 200
    assert "Painel de moderação" in html(c, "/perfil")


def test_ver_denuncia_com_prova_e_reativar(app):
    gol, vit = golpe(app)
    mod = moderador(app)
    pagina = html(mod, "/moderacao")
    assert "Golpista" in pagina and "Suspensa até revisão" in pagina and "me empresta 50 no pix?" in pagina
    obs = pessoa(app, "Obs", "obs@e.com")
    from tests.test_meu_par import fila
    assert "Golpista" not in fila(obs)
    mod.post(f"/moderacao/conta/{gol.uid}/reativar")
    assert "Golpista" in fila(obs)
    assert "Nenhuma denúncia aberta" in html(mod, "/moderacao")
    assert "reativou conta" in html(mod, "/moderacao")


def test_banir_tira_de_tudo_e_impede_voltar(app):
    gol, vit = golpe(app)
    mod = moderador(app)
    mod.post(f"/moderacao/conta/{gol.uid}/banir", data={"motivo": "pediu pix"})
    # a sessão do banido vira visitante
    assert 'aria-label="Entrar"' in html(gol, "/")
    # não entra de novo com o mesmo e-mail
    r = gol.post("/entrar/demo", data={"nome": "Outro nome", "email": "golpe@e.com"}, follow_redirects=True)
    assert "foi banida" in r.get_data(as_text=True)
    assert 'aria-label="Entrar"' in html(gol, "/")
    assert "golpe@e.com" in html(mod, "/moderacao")
    # desbanir
    mod.post(f"/moderacao/conta/{gol.uid}/desbanir")
    r = gol.post("/entrar/demo", data={"nome": "Golpista", "email": "golpe@e.com"}, follow_redirects=True)
    assert "Pronto, tu entrou" in r.get_data(as_text=True)


def test_resenha_restaurar_e_apagar(app):
    autor = pessoa(app, "Autor", "a@e.com")
    autor.post("/resenha/postar", data={"tipo": "resenha", "texto": "post polêmico aqui"})
    pid = int(re.findall(r'id="post-(\d+)"', html(autor, "/resenha"))[0])
    for i in range(3):
        j = pessoa(app, f"J{i}", f"j{i}@e.com")
        j.post(f"/resenha/post/{pid}/denunciar", data={"motivo": "outro"})
    mod = moderador(app)
    assert "post polêmico aqui" in html(mod, "/moderacao")
    mod.post(f"/moderacao/post/{pid}/restaurar")
    leitor = pessoa(app, "Leitor", "l@e.com")
    assert "post polêmico aqui" in html(leitor, "/resenha")
    mod.post(f"/moderacao/post/{pid}/apagar")
    assert "post polêmico aqui" not in html(leitor, "/resenha")


def test_sair_do_modo_moderador(app):
    mod = moderador(app)
    mod.post("/moderacao/sair")
    assert mod.get("/moderacao").status_code == 404


def test_horario_de_campina_grande():
    from app.moderacao import data_cg
    assert data_cg("2026-11-28 02:01:00") == "27/11 23:01"
