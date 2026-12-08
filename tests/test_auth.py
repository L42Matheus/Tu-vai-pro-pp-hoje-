import re
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from app import auth, create_app
from app.auth import ErroLogin


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


@pytest.fixture
def client(app):
    return app.test_client()


class GoogleFalso:
    def __init__(self, perfil=None, erro=False):
        self.perfil = perfil or {"sub": "g-123", "email": "Lu@Gmail.com", "email_verified": True,
                                 "given_name": "Lu", "picture": "https://lh3.googleusercontent.com/x"}
        self.erro = erro

    def url_autorizacao(self, state, challenge, redirect_uri):
        return f"https://accounts.google.com/auth?state={state}&redirect_uri={redirect_uri}"

    def trocar_codigo(self, code, verifier, redirect_uri):
        if self.erro:
            raise ErroLogin("falhou")
        assert code == "codigo-ok" and verifier
        return self.perfil


def login_google(client, proximo="/perfil"):
    r = client.get(f"/entrar/google?proximo={proximo}")
    state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
    return client.get(f"/entrar/google/retorno?state={state}&code=codigo-ok")


def uid(client):
    with client.session_transaction() as s:
        return s.get("uid")


def test_visitante_ve_entrar_e_perfil_exige_login(client):
    html = client.get("/").get_data(as_text=True)
    assert 'aria-label="Entrar"' in html
    assert "/entrar" in client.get("/perfil").headers["Location"]


def test_visitante_nao_vira_conta_ate_entrar(app, client):
    from app.db import get_db
    for url in ["/", "/programacao", "/meu-sao-joao", "/resenha", "/explorar"]:
        assert client.get(url).status_code == 200
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 0  # só olhou: nada no banco
    visitante = uid(client)
    r = client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@exemplo.com"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    # conta nova: primeiro a oferta do Passe, com "Agora não" pro perfil
    assert "Pronto, tu entrou" in html and "Tua conta tá" in html and 'href="/perfil">Agora não' in html
    assert uid(client) == visitante  # o id da sessão vira a conta (o rascunho da Resenha vai junto)
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1
    # o correio de exemplo chega uma vez, na conta nova
    assert client.get("/correio").get_data(as_text=True).count("assim chega um correio elegante") == 1


def test_login_em_outro_aparelho_entra_na_mesma_conta(app):
    a, b = app.test_client(), app.test_client()
    a.post("/entrar/demo", data={"nome": "Lu", "email": "lu@exemplo.com"})
    conta = uid(a)
    a.post("/meu-sao-joao/dia/1")
    b.post("/entrar/demo", data={"nome": "Lu", "email": "lu@exemplo.com"})
    assert uid(b) == conta
    assert "<strong>1</strong><span>/30</span>" in b.get("/meu-sao-joao").get_data(as_text=True)
    assert b.get("/correio").get_data(as_text=True).count("assim chega um correio elegante") == 1


def test_passe_vale_em_qualquer_aparelho(app):
    a, b = app.test_client(), app.test_client()
    a.post("/entrar/demo", data={"nome": "Lu", "email": "lu@exemplo.com"})
    r = a.post("/passe/comprar", data={"aceite": "sim"})
    pag = r.headers["Location"].split("/")[-1]
    a.post(f"/passe/pagamento/{pag}/simular")
    b.post("/entrar/demo", data={"nome": "Lu", "email": "lu@exemplo.com"})
    assert "Tu já tem o Passe do PP" in b.get("/passe").get_data(as_text=True)


def test_sair_volta_a_ser_visitante(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@exemplo.com"})
    conta = uid(client)
    client.post("/sair")
    client.get("/")
    assert uid(client) != conta
    assert 'aria-label="Entrar"' in client.get("/").get_data(as_text=True)


def test_google_login(app, client):
    app.extensions["google"] = GoogleFalso()
    assert client.post("/entrar/demo", data={"nome": "x", "email": "x@x.com"}).status_code == 404
    r = login_google(client)
    assert r.headers["Location"].endswith("/perfil")
    html = client.get("/perfil").get_data(as_text=True)
    assert "Lu" in html and "lu@gmail.com" in html and "Google" in html and "lh3.googleusercontent.com" in html


def test_google_state_errado_e_falha(app, client):
    app.extensions["google"] = GoogleFalso()
    client.get("/entrar/google")
    assert client.get("/entrar/google/retorno?state=errado&code=codigo-ok").status_code == 400
    app.extensions["google"] = GoogleFalso(erro=True)
    r = login_google(client)
    assert r.headers["Location"].endswith("/entrar")
    assert "/entrar" in client.get("/perfil").headers["Location"]


def test_google_exige_email_verificado(app, client):
    app.extensions["google"] = GoogleFalso({"sub": "g-9", "email": "a@b.com", "email_verified": False})
    login_google(client)
    assert "/entrar" in client.get("/perfil").headers["Location"]


def test_proximo_nao_redireciona_pra_fora(client):
    r = client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com", "proximo": "//evil.com"})
    assert r.headers["Location"].endswith("/perfil")


def test_idade_e_regra_18(client):
    assert auth.idade("2000-06-24", date(2018, 6, 23)) == 17
    assert auth.idade("2000-06-24", date(2018, 6, 24)) == 18
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    r = client.post("/passe/comprar", data={"aceite": "sim"})
    client.post(r.headers["Location"] + "/simular")
    # sem data de nascimento: pede pra completar
    r = client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"})
    assert "/perfil/editar?completar=1" in r.headers["Location"]
    hoje = date.today()
    menor = date(hoje.year - 16, 1, 1).isoformat()
    client.post("/perfil", data={"nome": "Lu", "nascimento": menor})
    assert client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"}).headers["Location"].endswith("/perfil")
    # não dá pra trocar a data depois
    client.post("/perfil", data={"nome": "Lu", "nascimento": "1990-01-01"})
    assert client.post("/correio/enviar", data={"perfil_id": "1", "mensagem": "Oi"}).headers["Location"].endswith("/perfil")


def test_perfil_mostra_passe_sem_reembolso(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    r = client.post("/passe/comprar", data={"aceite": "sim"})
    client.post(r.headers["Location"] + "/simular")
    pagina = client.get("/perfil").get_data(as_text=True)
    assert "Passe do PP ativo" in pagina and "Pagamento único" in pagina and "reembolso" not in pagina.lower()
    assert client.post("/passe/reembolso").status_code in (404, 405)


def test_apagar_conta(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    client.post("/meu-sao-joao/dia/5")
    r = client.post("/perfil/apagar", data={"confirmo": "nao"}, follow_redirects=True)
    assert "digita APAGAR" in r.get_data(as_text=True)
    client.post("/perfil/apagar", data={"confirmo": "APAGAR"})
    client.get("/")
    # entrar de novo com o mesmo e-mail cria conta nova, vazia
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    assert "0/30 dias" in client.get("/perfil").get_data(as_text=True)


@pytest.mark.sqlite
def test_migracao_banco_antigo(tmp_path):
    import sqlite3
    caminho = tmp_path / "antigo.sqlite3"
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE usuarios (id TEXT PRIMARY KEY, nome TEXT NOT NULL DEFAULT 'Forrozeiro(a)', total_dias INTEGER NOT NULL DEFAULT 30, criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
    con.execute("INSERT INTO usuarios (id) VALUES ('velho')")
    con.commit(); con.close()
    create_app({"TESTING": True, "DATABASE": str(caminho), "SECRET_KEY": "t"})
    con = sqlite3.connect(caminho)
    cols = {r[1] for r in con.execute("PRAGMA table_info(usuarios)")}
    assert {"email", "foto", "nascimento"} <= cols


@pytest.mark.sqlite
def test_renomeia_turma_turistas_em_banco_existente(tmp_path):
    import sqlite3
    caminho = str(tmp_path / "t.sqlite3")
    create_app({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t"})
    con = sqlite3.connect(caminho)
    con.execute("UPDATE grupos SET nome = 'Turistas de Recife' WHERE id = 1"); con.commit(); con.close()
    create_app({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t"})
    con = sqlite3.connect(caminho)
    assert con.execute("SELECT nome FROM grupos WHERE id = 1").fetchone()[0] == "Turistando no PP"


def test_perfil_vitrine_e_edicao(client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    client.post("/meu-sao-joao/dia/1")
    client.post("/perfil", data={"nome": "Lu", "apelido": "Lu do Xote", "cidade": "Patos – PB",
                                 "bio": "Forró até amanhecer", "nascimento": "1994-06-23",
                                 "com_interesses": "1", "interesse": ["Curtir os shows", "inventado"]})
    pagina = client.get("/perfil").get_data(as_text=True)
    for trecho in ["Lu do Xote", "Patos – PB", "Forró até amanhecer", "Curtir os shows", "Estreante do PP",
                   "dias no PP", "Editar perfil", "Meu RG Junino", "Conquistas", "Meus posts", "Minhas turmas"]:
        assert trecho in pagina, trecho
    assert "inventado" not in pagina
    editar = client.get("/perfil/editar").get_data(as_text=True)
    assert "23/06/1994" in editar and 'value="Curtir os shows" checked' in editar
    # salvar sem o bloco de interesses (ex.: outro formulário) não apaga os interesses
    client.post("/perfil", data={"nome": "Lu"})
    assert "Curtir os shows" in client.get("/perfil").get_data(as_text=True)


def test_cadastro_com_confirmacao_e_recuperacao(app, client, monkeypatch):
    import re
    from app import contas_email

    links = []

    class SMTPFalso:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send_message(self, mensagem):
            texto = mensagem.get_body(preferencelist=("plain",)).get_content()
            html = mensagem.get_body(preferencelist=("html",)).get_content()
            link = re.search(r"https://\S+", texto).group(0)
            assert f'href="{link}"' in html and "O link vale por 30 minutos" in html  # e-mail com a arte do app
            links.append(urlparse(link).path)

    def enviar_formulario(url, **campos):
        pagina = client.get(url).get_data(as_text=True)
        csrf = re.search(r'name="csrf" value="([^"]+)"', pagina).group(1)
        return client.post(url, data={"csrf": csrf, **campos})

    app.config.update(AUTH_PUBLIC_URL="https://pp.example.com", SMTP_HOST="smtp.example.com",
                      SMTP_FROM="contato@example.com", SMTP_USER="")
    monkeypatch.setattr(contas_email.smtplib, "SMTP_SSL", SMTPFalso)
    destino = "/resenha?filtro=look"
    senha = "uma senha original"
    assert enviar_formulario("/cadastro", nome="Lu", email="lu@example.com",
                            senha=senha, proximo=destino).status_code == 302
    assert enviar_formulario("/entrar", email="lu@example.com", senha=senha).location.startswith("/entrar")
    confirmacao = links[-1]
    assert app.test_client().get(confirmacao).status_code == 404
    # conta nova vê a oferta do Passe; "Agora não" volta pro destino
    assert enviar_formulario(confirmacao).location == "/passe?origem=conta&proximo=/resenha?filtro%3Dlook"
    assert client.get("/perfil").status_code == 200
    enviar_formulario("/senha", email="lu@example.com")
    redefinir = links[-1]
    nova = "uma senha diferente"
    assert enviar_formulario(redefinir, senha=nova).location.startswith("/entrar")
    assert client.get(redefinir).status_code == 404
    assert client.get("/perfil").location.startswith("/entrar")
    assert enviar_formulario("/entrar", email="lu@example.com", senha=senha).location.startswith("/entrar")
    assert enviar_formulario("/entrar", email="lu@example.com", senha=nova, proximo=destino).location == destino


def test_login_demo_desabilitado_fora_dos_testes(app, client):
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@example.com"})
    app.config["TESTING"] = False
    assert client.get("/entrar/demo").status_code == 404
    assert client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@example.com"}).status_code == 404
    assert client.get("/perfil").location.startswith("/entrar")


def test_botao_google_vem_embaixo_no_entrar_e_no_cadastro(tmp_path):
    from app import create_app
    sem = create_app({"TESTING": True, "DATABASE": str(tmp_path / "a.sqlite3"), "SECRET_KEY": "t"}).test_client()
    assert "Entrar com Google" not in sem.get("/entrar").get_data(as_text=True)
    com = create_app({"TESTING": True, "DATABASE": str(tmp_path / "b.sqlite3"), "SECRET_KEY": "t",
                      "GOOGLE_CLIENT_ID": "id", "GOOGLE_CLIENT_SECRET": "segredo"}).test_client()
    for url in ["/entrar", "/cadastro"]:
        pagina = com.get(url).get_data(as_text=True)
        assert "Entrar com Google" in pagina and 'class="auth-divisor">ou<' in pagina
        assert pagina.index('type="email"') < pagina.index("Entrar com Google")


def _conta_email(app, email, senha="senha-forte-1", verificado=1):
    from werkzeug.security import generate_password_hash
    from tests.banco import executar
    executar(app, "INSERT INTO contas_email (email, nome, senha_hash, verificado) VALUES (?, ?, ?, ?)",
             (email, "Lu", generate_password_hash(senha, method="pbkdf2:sha256:1000"), verificado))


def _entrar_email(client, email, senha="senha-forte-1"):
    import re
    pagina = client.get("/entrar").get_data(as_text=True)
    csrf = re.search(r'name="csrf" value="([^"]+)"', pagina).group(1)
    return client.post("/entrar", data={"csrf": csrf, "email": email, "senha": senha})


def test_google_e_email_confirmado_com_mesmo_endereco_sao_a_mesma_conta(app, client):
    app.extensions["google"] = GoogleFalso()
    # 1) conta de e-mail e senha (já confirmada), marca uma noite
    _conta_email(app, "lu@gmail.com")
    _entrar_email(client, "lu@gmail.com")
    conta = uid(client)
    client.post("/meu-sao-joao/dia/5")
    client.post("/sair")
    # 2) entra com o Google (mesmo e-mail): cai na mesma conta, sem oferta de conta nova
    r = login_google(client)
    assert uid(client) == conta and "/passe?origem=conta" not in r.location
    assert "1/30 dias" in client.get("/perfil").get_data(as_text=True)
    # 3) e o e-mail e senha continuam funcionando na mesma conta
    client.post("/sair")
    _entrar_email(client, "lu@gmail.com")
    assert uid(client) == conta


def test_google_primeiro_e_depois_email_confirmado_tambem_juntam(app, client):
    app.extensions["google"] = GoogleFalso()
    login_google(client)
    conta = uid(client)
    client.post("/sair")
    _conta_email(app, "lu@gmail.com")
    _entrar_email(client, "lu@gmail.com")
    assert uid(client) == conta


def test_conta_banida_nao_volta_por_outro_jeito_de_entrar(app, client):
    from tests.banco import executar
    app.extensions["google"] = GoogleFalso()
    _conta_email(app, "lu@gmail.com")
    _entrar_email(client, "lu@gmail.com")
    executar(app, "UPDATE usuarios SET banido_em = CURRENT_TIMESTAMP WHERE id = ?", (uid(client),))
    client.post("/sair")
    r = login_google(client)
    assert "banida" in client.get(r.location).get_data(as_text=True)
    from app.db import get_db
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM identidades WHERE provedor = 'google'").fetchone()[0] == 0
