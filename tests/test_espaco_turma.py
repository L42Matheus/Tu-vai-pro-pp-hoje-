from io import BytesIO
import re
from urllib.parse import urlsplit

from PIL import Image
import pytest

from app import create_app
from app.db import get_db
from tests.test_cartas import pessoa
from tests.test_turmas_par import criar_turma, html


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "turmas.sqlite"), "SECRET_KEY": "t"})


def csrf(c, pagina):
    return re.search(r'name="csrf" value="([^"]+)"', html(c, pagina)).group(1)


def test_encontro_recado_e_confirmacao(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    base = f"/bora-junto/{criar_turma(ana)}"
    bia.post(base + "/entrar")
    token_ana, token_bia = csrf(ana, base), csrf(bia, base)
    assert bia.post(base + "/encontro", data={"csrf": token_bia}).status_code == 403
    dados = {"quando": "Sexta 20h", "onde": "Entrada principal", "recado": "Vamos de camisa xadrez!"}
    ana.post(base + "/encontro", data={"csrf": token_ana, **dados})
    assert "Vamos de camisa xadrez!" in html(bia, base)
    assert "Vamos de camisa xadrez!" not in html(app.test_client(), base)
    bia.post(base + "/confirmar", data={"csrf": token_bia, "confirmar": "sim", **dados})
    assert "1 pessoa confirmou" in html(ana, base)
    ana.post(base + "/encontro", data={"csrf": token_ana, **dados, "quando": "Sábado 20h"})
    bia.post(base + "/confirmar", data={"csrf": token_bia, "confirmar": "sim", **dados})
    assert "0 pessoas confirmaram" in html(ana, base)


@pytest.mark.parametrize("acesso", [{"acesso": "convite"}, {"privado": "sim"}], ids=["formulario", "legado"])
def test_convite_restrito_rotacao_e_saida(app, acesso):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    base = ana.post("/bora-junto/criar", data={"nome": "Roda de forró reservada", **acesso}).location
    assert "Roda de forró reservada" not in html(bia, "/bora-junto")
    for aba in ["hoje", "chat", "mural", "memorias"]:
        assert bia.get(base + "?aba=" + aba).status_code == 404
    link = urlsplit(re.search(r'value="([^"]+/convite/[^"]+)"', html(ana, base)).group(1)).path
    assert bia.get(link).headers["Referrer-Policy"] == "no-referrer"
    assert bia.post(link).status_code == 400
    assert bia.post(link, data={"csrf": csrf(bia, link)}).location == base
    assert "Roda de forró reservada" in html(bia, "/bora-junto")
    ana.post(base + "/privacidade", data={"acao": "novo", "csrf": csrf(ana, base)})
    assert app.test_client().get(link).status_code == 404
    assert bia.get(base + "?aba=chat&tema=0").status_code == 200
    bia.post(base + "/entrar")
    assert bia.get(base).status_code == 404


def test_chat_resposta_mencao_reacao_e_leitura(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    base = f"/bora-junto/{criar_turma(ana)}"
    bia.post(base + "/entrar")
    outro = f"/bora-junto/{criar_turma(ana, 'Outra turma')}"
    ana.post(outro + "/mensagem", data={"texto": "Mensagem reservada"})
    ana.post(base + "/mensagem", data={"texto": "Bora ver a quadrilha?"})
    token = csrf(bia, base + "?aba=chat&tema=0")
    assert bia.post(base + "/mensagem", data={"csrf": token, "texto": "Não vaza", "resposta": "1"}).status_code == 404
    bia.post(base + "/mensagem", data={"csrf": token, "texto": "Bora! <oi>", "resposta": "2", "mencao": ana.uid})
    assert "1 menção nova" in html(ana, "/conexoes")
    pagina = html(ana, base + "?aba=chat&tema=0")
    assert "Primeira não lida" in pagina and "@Ana" in pagina and "Bora! &lt;oi&gt;" in pagina
    mensagens = ana.get(base + "/novas?depois=2").json["mensagens"]
    assert mensagens[0]["resposta_texto"] == "Bora ver a quadrilha?" and mensagens[0]["me_mencionou"]
    token_ana = csrf(ana, base + "?aba=chat&tema=0")
    reagir = base + "/mensagem/3/reagir"
    dados = {"csrf": token_ana, "reacao": "fogo"}
    ana.post(reagir, data=dados)
    assert ana.get(base + "/novas?depois=2").json["mensagens"][0]["reacoes"]["fogo"] == 1
    ana.post(reagir, data=dados)
    assert ana.get(base + "/novas?depois=2").json["mensagens"][0]["reacoes"]["fogo"] == 0
    ana.post(base + "/lidas", data={"csrf": token_ana, "ate": "3"})
    assert "1 menção nova" not in html(ana, "/conexoes")
    assert "Primeira não lida" not in html(ana, base + "?aba=chat&tema=0")


def test_mural_foto_enquete_e_memoria_com_consentimento(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    base = f"/bora-junto/{criar_turma(ana)}"
    bia.post(base + "/entrar")
    mural, album = base + "?aba=mural", base + "?aba=memorias"
    token_ana, token_bia = csrf(ana, mural), csrf(bia, mural)
    foto = BytesIO()
    Image.new("RGB", (40, 50), "purple").save(foto, format="PNG")
    foto.seek(0)
    assert bia.post(base + "/mural", data={"csrf": token_bia, "texto": "Nossa primeira quadrilha",
                                          "foto": (foto, "quadrilha.png")}).location == mural
    assert "Nossa primeira quadrilha" in html(ana, mural)
    fonte = base + "/mural/1"
    assert ana.get(fonte + "/foto").mimetype == "image/jpeg"
    cris = pessoa(app, "Cris", "cris@e.com")
    assert cris.get(fonte + "/foto").status_code == 404
    assert "Nossa primeira quadrilha" not in html(cris, mural)
    assert ana.post(fonte + "/guardar", data={"csrf": token_ana}).status_code == 403
    assert "Nossa primeira quadrilha" not in html(ana, album)
    bia.post(fonte + "/guardar", data={"csrf": token_bia})
    assert "Nossa primeira quadrilha" in html(ana, album)
    ana.post(fonte + "/capa", data={"csrf": token_ana})
    assert "Capa do álbum" in html(ana, album)
    bia.post(fonte + "/retirar", data={"csrf": token_bia})
    assert "Nossa primeira quadrilha" not in html(ana, album)
    assert "Nossa primeira quadrilha" in html(ana, mural)
    ana.post(base + "/mural", data={"csrf": token_ana, "texto": "Qual show?", "tipo": "enquete",
                                  "opcoes": "Forró\nQuadrilha"})
    for opcao in [0, 1]:
        bia.post(base + "/mural/2/votar", data={"csrf": token_bia, "opcao": str(opcao)})
    with app.app_context():
        assert tuple(get_db().execute("SELECT COUNT(*), MAX(opcao) FROM grupo_votos").fetchone()) == (1, 1)


def test_chat_por_temas_com_leitura_separada(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    gid = criar_turma(ana)
    base = f"/bora-junto/{gid}"
    bia.post(base + "/entrar")
    lista = base + "?aba=chat"
    token_ana, token_bia = csrf(ana, lista), csrf(bia, lista)
    carona = ana.post(base + "/tema", data={"csrf": token_ana, "titulo": "  Carona   pro sábado "}).location
    assert "tema=" in carona
    tid = int(carona.split("tema=")[1].split("#")[0].split("&")[0])
    # mesmo nome não duplica
    assert bia.post(base + "/tema", data={"csrf": token_bia, "titulo": "carona pro sábado"}).location == carona
    ana.post(base + "/mensagem", data={"csrf": token_ana, "texto": "Quem tem carro?", "tema": str(tid)})
    ana.post(base + "/mensagem", data={"csrf": token_ana, "texto": "Oi geral"})
    pagina = html(bia, lista)
    assert "Carona pro sábado" in pagina and "Quem tem carro?" in pagina and "Geral" in pagina
    # cada tema mostra só as suas mensagens
    no_tema = html(bia, f"{base}?aba=chat&tema={tid}")
    assert "Quem tem carro?" in no_tema and "Oi geral" not in no_tema
    assert "Quem tem carro?" not in html(bia, f"{base}?aba=chat&tema=0")
    # ler o tema não marca o Geral como lido
    bia.post(base + "/lidas", data={"csrf": token_bia, "ate": "1", "tema": str(tid)})
    assert "Primeira não lida" not in html(bia, f"{base}?aba=chat&tema={tid}")
    assert "Primeira não lida" in html(bia, f"{base}?aba=chat&tema=0")
    # resposta precisa ser do mesmo tema; tema de outra turma não vale
    assert bia.post(base + "/mensagem", data={"csrf": token_bia, "texto": "x", "resposta": "2",
                                             "tema": str(tid)}).status_code == 404
    outra = f"/bora-junto/{criar_turma(cris, 'Outra')}"
    assert cris.get(f"{outra}?aba=chat&tema={tid}").status_code == 404
    # só admin ou quem criou apaga o tema
    assert bia.post(f"{base}/tema/{tid}/apagar", data={"csrf": token_bia}).status_code == 403
    ana.post(f"{base}/tema/{tid}/apagar", data={"csrf": token_ana})
    assert f"tema={tid}" not in html(bia, lista)
    assert bia.get(f"{base}?aba=chat&tema={tid}").status_code == 404


def test_chat_sem_temas_abre_no_geral_e_tema_parado_arquiva(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    gid = criar_turma(ana)
    base = f"/bora-junto/{gid}"
    pagina = html(ana, base + "?aba=chat")
    assert "Conversa da turma" in pagina and "Novo tema" in pagina and "Voltar pros temas" not in pagina
    token = csrf(ana, base + "?aba=chat")
    ana.post(base + "/tema", data={"csrf": token, "titulo": "Carona"})
    ana.post(base + "/tema", data={"csrf": token, "titulo": "Quadrilha antiga"})
    from tests.banco import executar
    executar(app, "UPDATE grupo_temas SET criado_em = '2000-01-01 00:00:00' WHERE titulo = 'Quadrilha antiga'")
    lista = html(ana, base + "?aba=chat")
    assert "Conversas da turma" in lista and "Arquivados (1)" in lista
    assert lista.index("Carona") < lista.index("Arquivados (1)") < lista.index("Quadrilha antiga")
