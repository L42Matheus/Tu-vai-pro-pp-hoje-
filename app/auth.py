"""Login: Google (OAuth 2.0 / OpenID Connect) ou modo demonstração.

Cada navegador começa como visitante anônimo (usuarios.id no cookie). Ao entrar,
a identidade do Google é ligada a uma conta e tudo o que o visitante fez
(dias, votos, interesses, correios, pagamentos) vai junto para ela.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
from urllib.parse import urlparse
from datetime import date, datetime, timezone
from functools import wraps
from typing import Optional

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)

from . import data
from .db import TURMA_DA_COMUNIDADE_SQL, get_db

bp = Blueprint("auth", __name__)

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NOME_PADRAO = "Forrozeiro(a)"
IDADE_MINIMA_SOCIAL = 18


class ErroLogin(Exception):
    pass


# ------------------------------------------------------------------ cliente Google
class GoogleOAuth:
    def __init__(self, client_id: str, client_secret: str, timeout: float = 15):
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout

    def url_autorizacao(self, state: str, code_challenge: str, redirect_uri: str) -> str:
        return GOOGLE_AUTH + "?" + urllib.parse.urlencode({
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        })

    def _json(self, req) -> dict:
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise ErroLogin(f"Google respondeu {e.code}: {e.read().decode(errors='replace')[:200]}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise ErroLogin(f"Sem conexão com o Google: {e}") from e

    def trocar_codigo(self, code: str, code_verifier: str, redirect_uri: str) -> dict:
        """Troca o código pelo token e devolve o perfil {sub, email, email_verified, name, picture}."""
        corpo = urllib.parse.urlencode({
            "code": code, "client_id": self.client_id, "client_secret": self.client_secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code", "code_verifier": code_verifier,
        }).encode()
        token = self._json(urllib.request.Request(GOOGLE_TOKEN, data=corpo, method="POST",
                                                  headers={"Content-Type": "application/x-www-form-urlencoded"}))
        if "access_token" not in token:
            raise ErroLogin("Google não devolveu o token de acesso.")
        req = urllib.request.Request(GOOGLE_USERINFO, headers={"Authorization": f"Bearer {token['access_token']}"})
        return self._json(req)


def criar_google(config: dict) -> Optional[GoogleOAuth]:
    if config.get("GOOGLE_CLIENT_ID") and config.get("GOOGLE_CLIENT_SECRET"):
        return GoogleOAuth(config["GOOGLE_CLIENT_ID"], config["GOOGLE_CLIENT_SECRET"])
    return None


def google() -> Optional[GoogleOAuth]:
    return current_app.extensions.get("google")


# ------------------------------------------------------------------ estado do usuário
def esta_logado(uid: str = None) -> bool:
    uid = uid or g.get("uid")
    return bool(uid) and get_db().execute(
        "SELECT 1 FROM identidades WHERE user_id = ?", (uid,)).fetchone() is not None


def idade(nascimento: Optional[str], hoje: date = None) -> Optional[int]:
    if not nascimento:
        return None
    try:
        n = date.fromisoformat(nascimento)
    except ValueError:
        return None
    hoje = hoje or date.today()
    return hoje.year - n.year - ((hoje.month, hoje.day) < (n.month, n.day))


def proximo_seguro(valor: Optional[str], padrao: str) -> str:
    if valor and valor.startswith("/") and not valor.startswith("//") and "\\" not in valor:
        return valor
    return padrao


def requer_login(view):
    @wraps(view)
    def envolvida(*args, **kwargs):
        if not esta_logado():
            if request.method == "GET":
                volta = request.full_path.rstrip("?")
            else:  # ação (POST): depois de entrar, volta pra página de onde veio
                origem = urlparse(request.referrer or "")
                volta = origem.path + (f"?{origem.query}" if origem.query else "") if origem.netloc == request.host else "/"
            flash("Entra na tua conta pra continuar.")
            return redirect(url_for("auth.entrar", proximo=proximo_seguro(volta, url_for("main.inicio"))))
        return view(*args, **kwargs)
    return envolvida


def requer_social(view):
    """Parte social: precisa de login, do Passe e de ter 18 anos ou mais."""
    @wraps(view)
    def envolvida(*args, **kwargs):
        from .passe import tem_passe
        if not esta_logado():
            flash("Entra na tua conta pra usar a parte de conhecer gente.")
            return redirect(url_for("auth.entrar", proximo=url_for("passe.pagina")))
        if not tem_passe():
            from .passe import preco_formatado
            flash(f"Essa é do Passe do PP. Por R$ {preco_formatado()} tu ativa as conexões da temporada!")
            return redirect(url_for("passe.pagina"))
        from .cartas import esta_suspenso
        if esta_suspenso(g.uid):
            flash("Tua conta tá em revisão por causa de uma denúncia. Enquanto isso, a parte social fica pausada.")
            return redirect(url_for("main.inicio"))
        anos = idade(g.usuario["nascimento"])
        if anos is None:
            flash("Antes, confirma tua data de nascimento: a parte social é só pra maiores de 18.")
            return redirect(url_for("auth.editar_perfil", completar=1))
        if anos < IDADE_MINIMA_SOCIAL:
            flash("A parte de conhecer gente é só pra maiores de 18. O resto do app é todo teu!")
            return redirect(url_for("auth.perfil"))
        return view(*args, **kwargs)
    return envolvida


@bp.app_context_processor
def contexto_auth():
    logado = esta_logado() if "uid" in g else False
    return {"logado": logado, "google_disponivel": google() is not None,
            "login_demo": demo_disponivel()}


# ------------------------------------------------------------------ juntar visitante -> conta
def mesclar(de: str, para: str):
    """Leva os dados do visitante `de` para a conta `para` e apaga o visitante."""
    db = get_db()
    for tabela, cols in [("presencas", "dia"), ("votos", "enquete_id, opcao"), ("curtidas", "meme_id"),
                         ("interesses", "interesse"), ("missoes_feitas", "missao_id"),
                         ("grupo_membros", "grupo_id")]:
        db.execute(f"INSERT OR IGNORE INTO {tabela} (user_id, {cols}) SELECT ?, {cols} FROM {tabela} WHERE user_id = ?",
                   (para, de))
    # o correio de boas-vindas que todo visitante recebe não deve aparecer duplicado
    bv = data.CORREIO_BOAS_VINDAS
    db.execute("""DELETE FROM correios WHERE user_id = ? AND direcao = 'recebido' AND perfil_id = ? AND mensagem = ?
                  AND EXISTS (SELECT 1 FROM correios WHERE user_id = ? AND direcao = 'recebido' AND perfil_id = ? AND mensagem = ?)""",
               (de, bv["perfil_id"], bv["mensagem"], para, bv["perfil_id"], bv["mensagem"]))
    db.execute("UPDATE correios SET user_id = ? WHERE user_id = ?", (para, de))
    db.execute("UPDATE pagamentos SET user_id = ? WHERE user_id = ?", (para, de))
    db.execute("UPDATE grupos SET criador = ? WHERE criador = ?", (para, de))
    db.execute("DELETE FROM usuarios WHERE id = ?", (de,))


def logar(provedor: str, sub: str, email: str, nome: Optional[str], foto: Optional[str]) -> str:
    """Liga a identidade a uma conta, leva junto os dados do visitante e abre a sessão.
    Devolve None se o e-mail ou a conta estiverem banidos."""
    db = get_db()
    if db.execute("SELECT 1 FROM banidos WHERE email = ?", ((email or "").lower(),)).fetchone():
        return None
    banida = db.execute("""SELECT 1 FROM identidades i JOIN usuarios u ON u.id = i.user_id
                           WHERE i.provedor = ? AND i.sub = ? AND u.banido_em IS NOT NULL""", (provedor, sub)).fetchone()
    if banida:
        return None
    atual = g.uid
    atual_logado = esta_logado(atual)
    row = db.execute("SELECT user_id FROM identidades WHERE provedor = ? AND sub = ?", (provedor, sub)).fetchone()
    nova = row is None
    if row is None and provedor in ("google", "email") and email:
        # mesmo e-mail já confirmado em outro jeito de entrar (Google <-> e-mail e senha): é a mesma pessoa,
        # então entra na mesma conta em vez de criar outra. Só junta com e-mail garantido dos dois lados:
        # o Google só manda e-mail verificado e a conta de e-mail só chega aqui depois de confirmada.
        row = db.execute(
            """SELECT i.user_id FROM identidades i
               LEFT JOIN contas_email c ON i.provedor = 'email' AND c.email = i.sub
               WHERE lower(i.email) = ? AND i.provedor <> ?
                 AND (i.provedor = 'google' OR (i.provedor = 'email' AND c.verificado = 1))
               ORDER BY i.criado_em LIMIT 1""", (email.lower(), provedor)).fetchone()
        if row and db.execute("SELECT banido_em FROM usuarios WHERE id = ?", (row["user_id"],)).fetchone()["banido_em"]:
            return None
        if row:
            db.execute("INSERT INTO identidades (provedor, sub, user_id, email) VALUES (?, ?, ?, ?)",
                       (provedor, sub, row["user_id"], email))
            nova = False
    if row:
        conta = row["user_id"]
        if conta != atual and not atual_logado:
            mesclar(atual, conta)
    else:
        if atual_logado or not atual:
            # outra conta já está aberta neste aparelho: a nova identidade ganha conta própria
            conta = uuid.uuid4().hex
        else:
            conta = atual  # o id do visitante (só na sessão até aqui) vira a conta
        if not db.execute("SELECT 1 FROM usuarios WHERE id = ?", (conta,)).fetchone():
            db.execute("INSERT INTO usuarios (id, total_dias) VALUES (?, ?)", (conta, data.TOTAL_DIAS_PADRAO))
            db.execute("""INSERT INTO correios (user_id, perfil_id, mensagem, direcao, status)
                          VALUES (?, ?, ?, 'recebido', 'pendente')""",
                       (conta, data.CORREIO_BOAS_VINDAS["perfil_id"], data.CORREIO_BOAS_VINDAS["mensagem"]))
        db.execute("INSERT INTO identidades (provedor, sub, user_id, email) VALUES (?, ?, ?, ?)",
                   (provedor, sub, conta, email))
    db.execute(
        """UPDATE usuarios SET email = ?, foto = COALESCE(foto, ?), logado_em = ?,
               nome = CASE WHEN nome = ? THEN ? ELSE nome END
           WHERE id = ?""",
        (email, foto, datetime.now(timezone.utc).isoformat(), NOME_PADRAO, (nome or "")[:30] or NOME_PADRAO, conta))
    db.commit()
    rascunho = session.get("rascunho_resenha") if not atual_logado or conta == atual else None
    # sessão nova a cada login (evita fixação de sessão)
    session.clear()
    session.permanent = True
    session["uid"] = conta
    session["provedor"] = provedor
    if rascunho:
        session["rascunho_resenha"] = rascunho
    if nova:
        session["conta_nova"] = True  # a primeira tela depois do cadastro é a oferta do Passe
    return conta


def destino_depois_de_entrar(proximo: str) -> str:
    """Conta recém-criada e sem Passe vê primeiro a oferta do Passe (com 'Agora não' pro destino)."""
    from .passe import tem_passe
    nova = session.pop("conta_nova", False)
    # quem já está a caminho do Passe (ou de completar o perfil pra comprar) segue o caminho que estava
    a_caminho = proximo.startswith(("/passe", "/perfil/editar", "/resenha/participar"))
    if nova and not a_caminho and not tem_passe(session.get("uid")):
        return url_for("passe.pagina", origem="conta", proximo=proximo)
    return proximo


# ------------------------------------------------------------------ rotas
@bp.get("/entrar")
def entrar():
    if esta_logado():
        return redirect(proximo_seguro(request.args.get("proximo"), url_for("auth.perfil")))
    proximo = proximo_seguro(request.args.get("proximo"), url_for("main.participar_resenha"))
    return render_template("entrar.html", proximo=proximo)


def _pkce() -> tuple:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


@bp.get("/entrar/google")
def entrar_google():
    cliente = google()
    if cliente is None:
        abort(404)
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)
    session["oauth"] = {"state": state, "verifier": verifier,
                        "proximo": proximo_seguro(request.args.get("proximo"), url_for("auth.perfil"))}
    return redirect(cliente.url_autorizacao(state, challenge, url_for("auth.google_retorno", _external=True)))


@bp.get("/entrar/google/retorno")
def google_retorno():
    cliente = google()
    pendente = session.pop("oauth", None)
    if cliente is None or not pendente:
        abort(404)
    if request.args.get("error"):
        flash("Login cancelado.")
        return redirect(url_for("auth.entrar"))
    if not secrets.compare_digest(request.args.get("state", ""), pendente["state"]):
        abort(400)
    try:
        perfil = cliente.trocar_codigo(request.args.get("code", ""), pendente["verifier"],
                                       url_for("auth.google_retorno", _external=True))
    except ErroLogin as e:
        current_app.logger.warning("Falha no login Google: %s", e)
        flash("Não deu pra entrar com o Google agora. Tenta de novo.")
        return redirect(url_for("auth.entrar"))
    if not perfil.get("sub") or not perfil.get("email") or not perfil.get("email_verified"):
        flash("Tua conta Google precisa ter um e-mail verificado.")
        return redirect(url_for("auth.entrar"))
    if logar("google", perfil["sub"], perfil["email"].lower(), perfil.get("given_name") or perfil.get("name"),
             perfil.get("picture")) is None:
        flash("Essa conta foi banida por violar as regras da comunidade.")
        return redirect(url_for("main.inicio"))
    flash("Pronto, tu entrou! Teu São João tá salvo na tua conta.")
    return redirect(destino_depois_de_entrar(pendente["proximo"]))


def demo_disponivel():
    if google() is not None:
        return False
    return current_app.testing or (
        current_app.config["LOGIN_DEMO_LOCAL"]
        and not current_app.config["MP_ACCESS_TOKEN"]
        and request.remote_addr in {"127.0.0.1", "::1"}
        and request.host.rsplit(":", 1)[0] in {"localhost", "127.0.0.1", "[::1]"}
    )


@bp.get("/entrar/demo")
def tela_demo():
    if not demo_disponivel():
        abort(404)
    return render_template("conta_email.html", modo="demo", proximo=request.args.get("proximo", ""))


@bp.post("/entrar/demo")
def entrar_demo():
    if not demo_disponivel():
        abort(404)
    nome = (request.form.get("nome") or "").strip()[:30]
    email = (request.form.get("email") or "").strip().lower()[:120]
    if not nome or not EMAIL_RE.match(email):
        flash("Coloca teu nome e um e-mail válido.")
        return redirect(url_for("auth.tela_demo", proximo=request.form.get("proximo")))
    if logar("demo", email, email, nome, None) is None:
        flash("Essa conta foi banida por violar as regras da comunidade.")
        return redirect(url_for("main.inicio"))
    flash("Pronto, tu entrou! (modo demonstração)")
    return redirect(destino_depois_de_entrar(proximo_seguro(request.form.get("proximo"), url_for("auth.perfil"))))


@bp.post("/sair")
def sair():
    session.clear()
    flash("Tu saiu da conta. Até a próxima noite no PP!")
    return redirect(url_for("main.bem_vindo"))


# ------------------------------------------------------------------ perfil
@bp.get("/perfil")
@requer_login
def perfil():
    from . import core, feed
    from .passe import passe_ativo
    db = get_db()
    uid = g.uid
    dias = db.execute("SELECT COUNT(*) FROM presencas WHERE user_id = ?", (uid,)).fetchone()[0]
    total = g.usuario["total_dias"]
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    posts = db.execute(
        """SELECT p.*, (SELECT COUNT(*) FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id != p.autor) AS curtidas,
                  (SELECT COUNT(*) FROM post_comentarios m WHERE m.post_id = p.id AND m.oculto = 0) AS comentarios
           FROM posts p WHERE p.autor = ? AND p.oculto = 0 AND (p.expira_em IS NULL OR p.expira_em > ?)
           ORDER BY p.id DESC""", (uid, agora)).fetchall()
    curtidas = db.execute("""SELECT COUNT(*) FROM post_curtidas c JOIN posts p ON p.id = c.post_id
                             WHERE p.autor = ? AND c.user_id != p.autor""", (uid,)).fetchone()[0]
    turmas = db.execute(f"""SELECT gr.id, gr.nome, gr.quando, gr.criador = ? AS criei FROM grupos gr
                            JOIN grupo_membros m ON m.grupo_id = gr.id
                            WHERE m.user_id = ? AND {TURMA_DA_COMUNIDADE_SQL} ORDER BY gr.id DESC""",
                        (uid, uid)).fetchall()
    interesses = [r["interesse"] for r in db.execute("SELECT interesse FROM interesses WHERE user_id = ?", (uid,))]
    provedores = [r["provedor"] for r in db.execute("SELECT provedor FROM identidades WHERE user_id = ?", (uid,))]
    meus_posts = [{"id": r["id"], "tipo": feed.TIPOS_POR_ID.get(r["tipo"], feed.TIPOS_POR_ID["resenha"]),
                   "texto": r["texto"], "quando": feed.ha_quanto(r["criado_em"]),
                   "curtidas": r["curtidas"], "comentarios": r["comentarios"]} for r in posts[:3]]
    return render_template(
        "perfil.html", dias=dias, total=total, titulo=core.titulo(dias, total),
        conquistas=core.tabela_conquistas(dias, total), proxima=core.proxima_conquista(dias, total),
        n_posts=len(posts), curtidas=curtidas, turmas=turmas, meus_posts=meus_posts,
        interesses=interesses, provedores=provedores, pag=passe_ativo(), anos=idade(g.usuario["nascimento"]))


@bp.get("/perfil/editar")
@requer_login
def editar_perfil():
    marcados = {r["interesse"] for r in get_db().execute("SELECT interesse FROM interesses WHERE user_id = ?", (g.uid,))}
    nasc = g.usuario["nascimento"]
    return render_template(
        "editar_perfil.html", interesses=data.INTERESSES, marcados=marcados,
        nascimento_br="/".join(reversed(nasc.split("-"))) if nasc else None,
        completar=request.args.get("completar"), hoje=date.today().isoformat())


@bp.post("/perfil")
@requer_login
def salvar_perfil():
    f = request.form
    nome = (f.get("nome") or "").strip()[:30] or NOME_PADRAO
    cidade = (f.get("cidade") or "").strip()[:40] or None
    bio = (f.get("bio") or "").strip()[:140] or None
    nascimento = (f.get("nascimento") or "").strip() or None
    if nascimento:
        anos = idade(nascimento)
        if anos is None or anos < 0 or anos > 110:
            flash("Data de nascimento inválida.")
            return redirect(url_for("auth.editar_perfil"))
    db = get_db()
    # a data de nascimento não muda depois de informada (evita burlar o 18+)
    db.execute("""UPDATE usuarios SET nome = ?, cidade = ?, bio = ?,
                  nascimento = COALESCE(nascimento, ?) WHERE id = ?""",
               (nome, cidade, bio, nascimento, g.uid))
    if "apelido" in f:
        db.execute("UPDATE usuarios SET apelido = ? WHERE id = ?", ((f.get("apelido") or "").strip()[:30] or None, g.uid))
    if f.get("com_interesses"):
        escolhidos = [i for i in f.getlist("interesse") if i in data.INTERESSES]
        db.execute("DELETE FROM interesses WHERE user_id = ?", (g.uid,))
        db.executemany("INSERT INTO interesses (user_id, interesse) VALUES (?, ?)", [(g.uid, i) for i in escolhidos])
    db.commit()
    flash("Perfil salvo!")
    return redirect(proximo_seguro(f.get("proximo"), url_for("auth.perfil")))


# ------------------------------------------------------------------ foto de perfil
LIMITE_FOTO = 2 * 1024 * 1024
NOME_FOTO = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp)$")
TIPOS_FOTO = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def tipo_da_imagem(dados: bytes) -> Optional[str]:
    """Confere pelos bytes (não pelo nome do arquivo): só JPEG, PNG ou WebP."""
    if dados[:3] == b"\xff\xd8\xff":
        return "jpg"
    if dados[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "webp"
    return None


def _apagar_arquivo_foto(url: Optional[str]):
    if url and url.startswith("/fotos/"):
        nome = url.rsplit("/", 1)[-1]
        if NOME_FOTO.match(nome):
            try:
                os.remove(os.path.join(current_app.config["FOTOS_DIR"], nome))
            except FileNotFoundError:
                pass


@bp.post("/perfil/foto")
@requer_login
def enviar_foto():
    arquivo = request.files.get("foto")
    dados = arquivo.read(LIMITE_FOTO + 1) if arquivo else b""
    ext = tipo_da_imagem(dados)
    if not dados or len(dados) > LIMITE_FOTO or ext is None:
        msg = "Escolhe uma foto em JPG, PNG ou WebP de até 2 MB."
        if request.accept_mimetypes.best == "application/json":
            return jsonify(ok=False, erro=msg), 400
        flash(msg)
        return redirect(url_for("auth.perfil"))
    nome = f"{secrets.token_hex(16)}.{ext}"
    with open(os.path.join(current_app.config["FOTOS_DIR"], nome), "wb") as f:
        f.write(dados)
    _apagar_arquivo_foto(g.usuario["foto"])
    db = get_db()
    db.execute("UPDATE usuarios SET foto = ? WHERE id = ?", (f"/fotos/{nome}", g.uid))
    from . import verificacao
    era_verificado = verificacao.desfazer(g.uid)
    db.commit()
    aviso = " Como a foto mudou, verifica de novo pra continuar no Meu par." if era_verificado else ""
    if request.accept_mimetypes.best == "application/json":
        return jsonify(ok=True, foto=f"/fotos/{nome}", aviso=aviso.strip() or None)
    flash("Foto atualizada!" + aviso)
    return redirect(url_for("auth.perfil"))


@bp.post("/perfil/foto/remover")
@requer_login
def remover_foto():
    _apagar_arquivo_foto(g.usuario["foto"])
    db = get_db()
    db.execute("UPDATE usuarios SET foto = NULL WHERE id = ?", (g.uid,))
    from . import verificacao
    era_verificado = verificacao.desfazer(g.uid)
    db.commit()
    flash("Foto removida." + (" Sem foto, tu sai do Meu par até verificar de novo." if era_verificado else ""))
    return redirect(url_for("auth.perfil"))


@bp.get("/fotos/<nome>")
def foto(nome):
    m = NOME_FOTO.match(nome)
    if not m:
        abort(404)
    resp = send_from_directory(current_app.config["FOTOS_DIR"], nome, mimetype=TIPOS_FOTO[m.group(1)])
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return resp


@bp.post("/perfil/apagar")
@requer_login
def apagar_conta():
    if request.form.get("confirmo") != "APAGAR":
        flash("Pra apagar, digita APAGAR no campo de confirmação.")
        return redirect(url_for("auth.perfil"))
    db = get_db()
    uid = g.uid
    from . import armazenamento
    # fotos da pessoa no bucket (posts e mural) também saem
    fotos_bucket = [c for r in db.execute(
        "SELECT f.chave FROM look_fotos f JOIN posts p ON p.id = f.post_id WHERE p.autor = ? AND f.chave IS NOT NULL", (uid,))
        for c in armazenamento.chaves_post(r["chave"])]
    fotos_bucket += [r["foto_chave"] for r in db.execute(
        "SELECT foto_chave FROM grupo_publicacoes WHERE autor = ? AND foto_chave IS NOT NULL", (uid,))]
    db.execute("""DELETE FROM contas_email WHERE email IN
                   (SELECT sub FROM identidades WHERE user_id = ? AND provedor = 'email')""", (uid,))
    for tabela in ["identidades", "presencas", "votos", "curtidas", "interesses", "missoes_feitas",
                   "grupo_membros", "correios"]:
        db.execute(f"DELETE FROM {tabela} WHERE user_id = ?", (uid,))
    db.execute("UPDATE grupos SET criador = NULL WHERE criador = ?", (uid,))
    db.execute("DELETE FROM cartas WHERE de_user = ? OR para_user = ?", (uid, uid))
    db.execute("UPDATE grupo_mensagens SET mencao = NULL WHERE mencao = ?", (uid,))
    db.execute("DELETE FROM grupo_mensagens WHERE autor = ?", (uid,))
    db.execute("DELETE FROM grupo_reacoes WHERE user_id = ?", (uid,))
    db.execute("DELETE FROM grupo_publicacoes WHERE autor = ?", (uid,))
    db.execute("DELETE FROM grupo_votos WHERE user_id = ?", (uid,))
    db.execute("DELETE FROM par_interesses WHERE de_user = ? OR para_user = ?", (uid, uid))
    db.execute("DELETE FROM par_dispensados WHERE user_id = ? OR alvo = ?", (uid, uid))
    db.execute("UPDATE usuarios SET meu_par_ativo = 0, objetivos = '[]' WHERE id = ?", (uid,))
    for tabela, coluna in [("posts", "autor"), ("post_comentarios", "autor"), ("post_curtidas", "user_id")]:
        db.execute(f"DELETE FROM {tabela} WHERE {coluna} = ?", (uid,))
    db.execute("DELETE FROM bloqueios WHERE user_id = ? OR bloqueado_id = ?", (uid, uid))
    db.execute("DELETE FROM pedidos_correio WHERE pagamento_id IN (SELECT id FROM pagamentos WHERE user_id = ?)", (uid,))
    db.execute("UPDATE pedidos_correio SET destino = NULL, mensagem = NULL WHERE destino = ?", (uid,))
    # pagamentos ficam guardados (obrigação fiscal), mas sem dados pessoais
    db.execute("UPDATE pagamentos SET email = '' WHERE user_id = ?", (uid,))
    _apagar_arquivo_foto(g.usuario["foto"])
    db.execute("""UPDATE usuarios SET nome = 'Conta apagada', email = NULL, foto = NULL, cidade = NULL,
                  bio = NULL, nascimento = NULL WHERE id = ?""", (uid,))
    db.commit()
    armazenamento.apagar(fotos_bucket)
    session.clear()
    flash("Tua conta foi apagada.")
    return redirect(url_for("main.inicio"))
