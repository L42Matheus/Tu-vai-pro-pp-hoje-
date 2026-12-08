"""Cadastro, login e recuperação com endereço de e-mail verificado."""
import hmac
import secrets
import smtplib
import ssl
import time
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage

from flask import abort, current_app, flash, redirect, render_template, request, session, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .auth import bp, esta_logado, logar, proximo_seguro
from .db import get_db

METODO_SENHA = "pbkdf2:sha256:600000"


def assinatura_senha(senha_hash):
    chave = current_app.secret_key
    if isinstance(chave, str):
        chave = chave.encode()
    return hmac.new(chave, senha_hash.encode(), "sha256").hexdigest()


def csrf_conta():
    if "csrf_conta" not in session:
        session["csrf_conta"] = secrets.token_urlsafe(24)
    return session["csrf_conta"]


bp.add_app_template_global(csrf_conta)


def validar_formulario():
    if not hmac.compare_digest(csrf_conta().encode(), request.form.get("csrf", "").encode()):
        abort(400)


def _destino():
    return proximo_seguro(request.values.get("proximo"), url_for("main.participar_resenha"))


def _email():
    email = request.form.get("email", "").strip().lower()
    if len(email) > 120 or not email.isascii() or any(c.isspace() for c in email):
        return ""
    try:
        endereco = Address(addr_spec=email)
    except (ValueError, HeaderParseError, IndexError):
        return ""
    return endereco.addr_spec if "." in endereco.domain else ""


def _limitar(acao, email):
    db = get_db()
    agora = int(time.time())
    db.execute("DELETE FROM tentativas_auth WHERE inicio <= ?", (agora - 900,))
    chaves = [(f"{acao}:ip:{request.remote_addr}", 35), (f"{acao}:email:{email}", 8)]
    for chave, limite in chaves:
        total = db.execute(
            """INSERT INTO tentativas_auth VALUES (?, ?, 1)
               ON CONFLICT(chave) DO UPDATE SET total = tentativas_auth.total + 1
               RETURNING total""", (chave, agora)).fetchone()[0]
        if total > limite:
            db.commit()
            abort(429)
    db.commit()


def _conta(email):
    return get_db().execute("SELECT * FROM contas_email WHERE email = ?", (email,)).fetchone()


def _token():
    return URLSafeTimedSerializer(current_app.secret_key, salt="ppzeiros-contas-email")


def _enviar(conta, rota, assunto, texto, *, titulo, botao, aviso="", **dados):
    config = current_app.config
    origem = config["AUTH_PUBLIC_URL"].rstrip("/")
    if not (origem.startswith("https://") and config["SMTP_HOST"] and config["SMTP_FROM"]
            and config["SECRET_KEY"] and config["SECRET_KEY"] != "dev-troque-em-producao"):
        return False
    token = _token().dumps({"email": conta["email"], "versao": assinatura_senha(conta["senha_hash"]), **dados})
    email = EmailMessage()
    email["From"], email["To"], email["Subject"] = config["SMTP_FROM"], conta["email"], assunto
    link = f"{origem}{url_for(rota, token=token)}"
    email.set_content(f"{titulo}\n\n{texto} {aviso}\n\n{link}\n\nO link vale por 30 minutos.")
    email.add_alternative(render_template("emails/acesso.html", assunto=assunto, previa=texto, titulo=titulo,
                                          texto=texto, botao=botao, aviso=aviso, link=link, origem=origem),
                          subtype="html")
    try:
        with smtplib.SMTP_SSL(config["SMTP_HOST"], int(config["SMTP_PORT"]),
                              context=ssl.create_default_context(), timeout=8) as smtp:
            if config["SMTP_USER"]:
                smtp.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
            smtp.send_message(email)
        return True
    except (OSError, ValueError, smtplib.SMTPException):
        current_app.logger.warning("Falha ao enviar e-mail de acesso")
        return False


def _abrir(token, finalidade):
    try:
        dados = _token().loads(token, max_age=1800)
    except BadData:
        abort(404)
    conta = _conta(dados["email"])
    if not conta or dados.get("finalidade") != finalidade or not hmac.compare_digest(
        dados["versao"], assinatura_senha(conta["senha_hash"])
    ):
        abort(404)
    return conta, dados


def _entrar(conta, proximo):
    if logar("email", conta["email"], conta["email"], conta["nome"], None) is None:
        flash("Essa conta está indisponível.")
        return redirect(url_for("auth.entrar", proximo=proximo))
    session["versao_senha"] = assinatura_senha(conta["senha_hash"])
    from .auth import destino_depois_de_entrar
    return redirect(destino_depois_de_entrar(proximo))


@bp.post("/entrar")
def entrar_email():
    validar_formulario()
    email, senha = _email(), request.form.get("senha", "")
    _limitar("entrar", email)
    conta = _conta(email)
    if conta and conta["verificado"] and len(senha) <= 128 and check_password_hash(conta["senha_hash"], senha):
        return _entrar(conta, _destino())
    flash("Confere teu e-mail e tua senha.")
    return redirect(url_for("auth.entrar", proximo=_destino()))


@bp.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if esta_logado():
        return redirect(_destino())
    if request.method == "GET":
        return render_template("conta_email.html", modo="cadastro", proximo=_destino())
    validar_formulario()
    email, senha = _email(), request.form.get("senha", "")
    nome = request.form.get("nome", "").strip()
    if not email or not 2 <= len(nome) <= 30 or not 8 <= len(senha) <= 128:
        flash("Confere os dados. A senha precisa ter pelo menos 8 caracteres.")
        return redirect(url_for("auth.cadastro", proximo=_destino()))
    _limitar("cadastro", email)
    db = get_db()
    conta = db.execute("""INSERT INTO contas_email (email, nome, senha_hash) VALUES (?, ?, ?)
                  ON CONFLICT(email) DO UPDATE SET nome = excluded.nome,
                  senha_hash = excluded.senha_hash WHERE contas_email.verificado = 0 RETURNING *""",
               (email, nome, generate_password_hash(senha, method=METODO_SENHA))).fetchone()
    db.commit()
    if conta:
        vinculo = secrets.token_urlsafe(24)
        session["confirmacao_cadastro"] = vinculo
        if not _enviar(conta, "auth.confirmar_email", "Confirma teu e-mail no aPPZeiros",
                       "Falta só um toque pra tu entrar na quadrilha do PP.",
                       titulo=f"Oi, {conta['nome']}! Bora pro arraiá?", botao="Confirmar meu e-mail",
                       aviso="Abre no mesmo celular (e navegador) em que tu fez o cadastro.",
                       finalidade="cadastro", vinculo=vinculo, proximo=_destino()):
            flash("O envio de e-mail está indisponível agora. Tenta mais tarde.")
            return redirect(url_for("auth.cadastro", proximo=_destino()))
    flash("Se o cadastro estiver disponível, tu vai receber um link pra confirmar teu e-mail.")
    return redirect(url_for("auth.entrar", proximo=_destino()))


@bp.route("/cadastro/confirmar/<token>", methods=["GET", "POST"])
def confirmar_email(token):
    conta, dados = _abrir(token, "cadastro")
    if conta["verificado"] or dados["vinculo"] != session.get("confirmacao_cadastro"):
        abort(404)
    if request.method == "GET":
        return render_template("conta_email.html", modo="confirmar")
    validar_formulario()
    db = get_db()
    alterado = db.execute("UPDATE contas_email SET verificado = 1 WHERE email = ? AND senha_hash = ? AND verificado = 0",
                          (conta["email"], conta["senha_hash"]))
    db.commit()
    if not alterado.rowcount:
        abort(404)
    return _entrar(conta, proximo_seguro(dados.get("proximo"), url_for("main.participar_resenha")))


@bp.route("/senha", methods=["GET", "POST"])
def recuperar_senha():
    if request.method == "GET":
        return render_template("conta_email.html", modo="recuperar", proximo=_destino())
    validar_formulario()
    email = _email()
    _limitar("senha", email)
    conta = _conta(email)
    if conta and conta["verificado"]:
        _enviar(conta, "auth.redefinir_senha", "Redefine tua senha no aPPZeiros",
                "Toca no botão pra escolher uma senha nova. Se tu não pediu a troca, é só ignorar.",
                titulo="Esqueceu a senha? Acontece!", botao="Criar senha nova",
                finalidade="senha", proximo=_destino())
    flash("Se esse e-mail tiver uma conta, tu vai receber um link pra redefinir a senha.")
    return redirect(url_for("auth.entrar", proximo=_destino()))


@bp.route("/senha/<token>", methods=["GET", "POST"])
def redefinir_senha(token):
    conta, dados = _abrir(token, "senha")
    if request.method == "GET":
        return render_template("conta_email.html", modo="redefinir")
    validar_formulario()
    senha = request.form.get("senha", "")
    if not 8 <= len(senha) <= 128:
        flash("A senha precisa ter pelo menos 8 caracteres.")
        return redirect(url_for("auth.redefinir_senha", token=token))
    db = get_db()
    alterado = db.execute("UPDATE contas_email SET senha_hash = ? WHERE email = ? AND senha_hash = ?",
                          (generate_password_hash(senha, method=METODO_SENHA), conta["email"], conta["senha_hash"]))
    db.commit()
    if not alterado.rowcount:
        abort(404)
    flash("Senha atualizada. Entra com tua nova senha.")
    return redirect(url_for("auth.entrar", proximo=dados.get("proximo")))
