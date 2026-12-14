"""Correio elegante entre pessoas reais: cartas, match, conversa, bloqueio e denúncia.

Regras:
- Só aparece (e só recebe correio) quem tem conta, Passe ativo e 18+.
- Quem recebe não sabe quem mandou até retribuir. Recusa é silenciosa:
  quem mandou continua vendo "aguardando".
- Se A manda para B e B já tinha mandado para A, vira match na hora.
- Bloqueio esconde as duas pessoas uma da outra e encerra a conversa.
- 3 denúncias de pessoas diferentes suspendem a conta automaticamente
  (some das listas) até alguém revisar. Denúncia de "pediu dinheiro / tentou
  vender algo" suspende na hora.
- Só aparece (e só manda correio) quem ativou o Meu par e aceitou as regras.
- Links e telefones na conversa só depois de algumas mensagens trocadas.
"""
from __future__ import annotations

import json

from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from . import data, seguranca
from .auth import idade, requer_login, requer_social, IDADE_MINIMA_SOCIAL
from .db import get_db
from .pagamentos import APROVADO

bp = Blueprint("cartas", __name__)

LIMITE_CARTAS_DIA = 20
LIMITE_CARTAS_DIA_CONTA_NOVA = 5
LIMITE_INTERESSES_DIA = 100
LIMITE_INTERESSES_DIA_CONTA_NOVA = 20
HORAS_CONTA_NOVA = 24
OBJETIVOS = [
    ("danca", "💃", "Par pra dançar"),
    ("amizade", "🤝", "Amizade"),
    ("xodo", "💘", "Um xodó"),
]
OBJETIVOS_POR_ID = {o[0]: {"id": o[0], "emoji": o[1], "nome": o[2]} for o in OBJETIVOS}
LIMITE_MENSAGEM = 500
DENUNCIAS_PARA_SUSPENDER = 3
MOTIVOS_DENUNCIA = [
    ("dinheiro", "Pediu dinheiro/Pix ou tentou vender algo"),
    ("assedio", "Assédio ou mensagem ofensiva"),
    ("perfil_falso", "Perfil falso ou golpe"),
    ("menor", "Parece ser menor de idade"),
    ("spam", "Spam ou propaganda"),
    ("outro", "Outro motivo"),
]
MOTIVOS = dict(MOTIVOS_DENUNCIA)
FUSO_CG = timezone(timedelta(hours=-3))  # Campina Grande: UTC-3, sem horário de verão


class ErroCarta(Exception):
    pass


# ------------------------------------------------------------------ consultas
def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def bloqueados(uid: str) -> set:
    """Quem eu bloqueei e quem me bloqueou."""
    rows = get_db().execute(
        "SELECT bloqueado_id AS outro FROM bloqueios WHERE user_id = ? "
        "UNION SELECT user_id AS outro FROM bloqueios WHERE bloqueado_id = ?", (uid, uid))
    return {r["outro"] for r in rows}


def suspensos() -> set:
    """Suspensos até revisão: 3 denúncias de pessoas diferentes, ou 1 de pedir dinheiro/vender."""
    rows = get_db().execute(
        """SELECT denunciado AS id FROM denuncias WHERE resolvida_em IS NULL GROUP BY denunciado
           HAVING COUNT(DISTINCT denunciante) >= ? OR SUM(CASE WHEN motivo = 'dinheiro' THEN 1 ELSE 0 END) >= 1
           UNION SELECT id FROM usuarios WHERE banido_em IS NOT NULL""",
        (DENUNCIAS_PARA_SUSPENDER,))
    return {r["id"] for r in rows}


def esta_suspenso(uid: str) -> bool:
    return uid in suspensos()


def par_ativo(uid: str) -> bool:
    """Aparece no Meu par: ativou e confirmou identidade e idade (+18) pela Didit."""
    row = get_db().execute("SELECT meu_par_ativo, verificado_em FROM usuarios WHERE id = ?", (uid,)).fetchone()
    return bool(row and row["meu_par_ativo"] and row["verificado_em"])


def conta_nova(uid: str) -> bool:
    row = get_db().execute("SELECT criado_em FROM usuarios WHERE id = ?", (uid,)).fetchone()
    limite = (datetime.now(timezone.utc) - timedelta(hours=HORAS_CONTA_NOVA)).strftime("%Y-%m-%d %H:%M:%S")
    return bool(row) and row["criado_em"] > limite


def objetivos_de(texto) -> list:
    try:
        return [OBJETIVOS_POR_ID[o] for o in json.loads(texto or "[]") if o in OBJETIVOS_POR_ID]
    except (ValueError, TypeError):
        return []


def pessoas_reais(uid: str) -> list:
    """Contas visíveis: Meu par ativado + login + Passe + 18+, sem bloqueio nem suspensão."""
    rows = get_db().execute(
        """SELECT u.id, u.nome, u.cidade, u.bio, u.foto, u.nascimento, u.objetivos FROM usuarios u
           WHERE u.id != ? AND u.meu_par_ativo = 1 AND u.verificado_em IS NOT NULL
             AND EXISTS (SELECT 1 FROM identidades i WHERE i.user_id = u.id)
             AND EXISTS (SELECT 1 FROM pagamentos p WHERE p.user_id = u.id AND p.produto = ? AND p.status = ?)
           ORDER BY u.logado_em DESC""",
        (uid, data.PASSE["produto"], APROVADO)).fetchall()
    fora = bloqueados(uid) | suspensos()
    pessoas = []
    for r in rows:
        anos = idade(r["nascimento"])
        if r["id"] in fora or anos is None or anos < IDADE_MINIMA_SOCIAL:
            continue
        pessoas.append({"id": r["id"], "nome": r["nome"], "idade": anos, "cidade": r["cidade"],
                        "bio": r["bio"], "foto": r["foto"], "objetivos": objetivos_de(r["objetivos"])})
    return pessoas


def _outro(carta, uid: str) -> str:
    return carta["para_user"] if carta["de_user"] == uid else carta["de_user"]


def carta_do_usuario(cid: int, uid: str):
    c = get_db().execute("SELECT * FROM cartas WHERE id = ? AND (de_user = ? OR para_user = ?)",
                         (cid, uid, uid)).fetchone()
    if c is None or _outro(c, uid) in bloqueados(uid):
        abort(404)
    return c


def _usuario(uid: str):
    return get_db().execute("SELECT id, nome, foto, cidade, nascimento FROM usuarios WHERE id = ?", (uid,)).fetchone()


def resumo(uid: str) -> dict:
    """Tudo que a tela do correio precisa sobre cartas reais."""
    db = get_db()
    fora = bloqueados(uid)
    rows = db.execute("SELECT * FROM cartas WHERE de_user = ? OR para_user = ? ORDER BY id DESC", (uid, uid)).fetchall()
    recebidas, enviadas, conversas = [], [], []
    for c in rows:
        outro = _outro(c, uid)
        if outro in fora:
            continue
        pessoa = _usuario(outro)
        item = {**dict(c), "outro": pessoa, "outro_idade": idade(pessoa["nascimento"]) if pessoa else None}
        if c["status"] == "match":
            ultima = db.execute("SELECT texto, autor FROM mensagens WHERE carta_id = ? ORDER BY id DESC LIMIT 1",
                                (c["id"],)).fetchone()
            nao_lidas = db.execute("SELECT COUNT(*) FROM mensagens WHERE carta_id = ? AND autor != ? AND lida = 0",
                                   (c["id"], uid)).fetchone()[0]
            conversas.append({**item, "ultima": ultima, "nao_lidas": nao_lidas})
        elif c["para_user"] == uid and c["status"] == "pendente":
            item["outro"] = None  # anônimo até retribuir
            recebidas.append(item)
        elif c["de_user"] == uid:
            item["status_visivel"] = "aguardando"  # recusa é silenciosa
            enviadas.append(item)
    return {"recebidas": recebidas, "enviadas": enviadas, "conversas": conversas}


def contagem_avisos(uid: str) -> int:
    """Badge do menu: correios reais pendentes + mensagens não lidas."""
    db = get_db()
    fora = bloqueados(uid)
    n = 0
    for c in db.execute("SELECT id, de_user, para_user, status FROM cartas WHERE (para_user = ? AND status = 'pendente') "
                        "OR ((de_user = ? OR para_user = ?) AND status = 'match')", (uid, uid, uid)):
        if _outro(c, uid) in fora:
            continue
        if c["status"] == "pendente":
            n += 1
        else:
            total, nao_lidas = db.execute(
                "SELECT COUNT(*), SUM(CASE WHEN autor != ? AND lida = 0 THEN 1 ELSE 0 END) FROM mensagens WHERE carta_id = ?", (uid, c["id"])).fetchone()
            n += (nao_lidas or 0) if total else 1  # match novo sem mensagens também avisa
    return n


# ------------------------------------------------------------------ ações
def validar_envio(de: str, para: str, mensagem: str):
    db = get_db()
    if not mensagem:
        raise ErroCarta("Escreve ou escolhe uma mensagem.")
    if not par_ativo(de):
        raise ErroCarta("Ativa teu Meu par pra mandar correio: assim tu também aparece pra galera.")
    if seguranca.tem_contato_externo(mensagem):
        raise ErroCarta("Correio não pode ter link, telefone nem rede social. Conversem aqui primeiro!")
    if para not in {p["id"] for p in pessoas_reais(de)}:
        raise ErroCarta("Essa pessoa não tá disponível pra receber correio.")
    if db.execute("""SELECT 1 FROM cartas WHERE status = 'match'
                     AND ((de_user = ? AND para_user = ?) OR (de_user = ? AND para_user = ?))""",
                  (de, para, para, de)).fetchone():
        raise ErroCarta("Vocês já deram match: a conversa tá em Conexões.")
    ja = db.execute("SELECT 1 FROM cartas WHERE de_user = ? AND para_user = ? AND status = 'pendente'",
                    (de, para)).fetchone()
    if ja:
        raise ErroCarta("Tu já mandou um correio pra essa pessoa. Agora é esperar!")
    desde = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    hoje = db.execute("SELECT COUNT(*) FROM cartas WHERE de_user = ? AND criado_em >= ?", (de, desde)).fetchone()[0]
    limite = LIMITE_CARTAS_DIA_CONTA_NOVA if conta_nova(de) else LIMITE_CARTAS_DIA
    if hoje >= limite:
        raise ErroCarta(f"Calma, forrozeiro(a)! O limite é {limite} correios por dia"
                        + (" nas primeiras 24 horas." if limite == LIMITE_CARTAS_DIA_CONTA_NOVA else "."))


def entregar(de: str, para: str, mensagem: str):
    """Entrega na mesma transação que consome o pagamento."""
    db = get_db()
    # mandar correio também é curtir
    db.execute("INSERT OR IGNORE INTO par_interesses (de_user, para_user) VALUES (?, ?)", (de, para))
    reciproca = db.execute("SELECT id FROM cartas WHERE de_user = ? AND para_user = ? AND status = 'pendente'",
                           (para, de)).fetchone()
    if reciproca:
        db.execute("UPDATE cartas SET status = 'match', respondido_em = ? WHERE id = ?", (_agora(), reciproca["id"]))
        db.execute("INSERT INTO mensagens (carta_id, autor, texto) VALUES (?, ?, ?)", (reciproca["id"], de, mensagem))
        return
    curtiu_antes = db.execute("SELECT 1 FROM par_interesses WHERE de_user = ? AND para_user = ?", (para, de)).fetchone()
    status = "match" if curtiu_antes else "pendente"
    db.execute("INSERT INTO cartas (de_user, para_user, mensagem, status, respondido_em) VALUES (?, ?, ?, ?, ?)",
               (de, para, mensagem, status, _agora() if curtiu_antes else None))


def demonstrar_interesse(de: str, para: str) -> tuple:
    """'Tenho interesse' silencioso. Se for mútuo, vira match. Devolve (resultado, carta_id)."""
    db = get_db()
    # Divide a trava de escrita com o Correio para que o interesse recíproco abra um único chat.
    db.execute("BEGIN IMMEDIATE")
    try:
        if not par_ativo(de):
            raise ErroCarta("Ativa teu Meu par primeiro.")
        if para not in {p["id"] for p in pessoas_reais(de)}:
            raise ErroCarta("Essa pessoa não tá disponível.")
        desde = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        hoje = db.execute("SELECT COUNT(*) FROM par_interesses WHERE de_user = ? AND criado_em >= ?", (de, desde)).fetchone()[0]
        limite = LIMITE_INTERESSES_DIA_CONTA_NOVA if conta_nova(de) else LIMITE_INTERESSES_DIA
        if hoje >= limite:
            raise ErroCarta(f"Limite de {limite} puxadas pro forró por dia. Volta amanhã!")
        db.execute("INSERT OR IGNORE INTO par_interesses (de_user, para_user) VALUES (?, ?)", (de, para))
        mutuo = db.execute("SELECT 1 FROM par_interesses WHERE de_user = ? AND para_user = ?", (para, de)).fetchone()
        if not mutuo:
            db.commit()
            return "enviado", None
        existente = db.execute(
            """SELECT * FROM cartas WHERE ((de_user = ? AND para_user = ?) OR (de_user = ? AND para_user = ?))
               AND status IN ('pendente', 'match') ORDER BY status = 'match' DESC, id LIMIT 1""",
            (de, para, para, de)).fetchone()
        if existente:
            if existente["status"] != "match":
                db.execute("UPDATE cartas SET status = 'match', respondido_em = ? WHERE id = ?", (_agora(), existente["id"]))
            cid = existente["id"]
        else:
            cid = db.execute("INSERT INTO cartas (de_user, para_user, mensagem, status, respondido_em) VALUES (?, ?, ?, 'match', ?)",
                             (para, de, "🎶 Um puxou o outro pro forró: deu match no Meu par de forró!", _agora())).lastrowid
        db.commit()
        return "match", cid
    except Exception:
        db.rollback()
        raise


@bp.post("/carta/<int:cid>/responder")
@requer_login
def responder(cid):
    acao = request.form.get("acao")
    if acao not in ("retribuir", "recusar"):
        abort(400)
    if acao == "retribuir":
        bloqueio = requer_social(lambda: None)()
        if bloqueio is not None:
            return bloqueio
    c = carta_do_usuario(cid, g.uid)
    if c["para_user"] != g.uid or c["status"] != "pendente":
        abort(404)
    db = get_db()
    novo = "match" if acao == "retribuir" else "recusado"
    db.execute("UPDATE cartas SET status = ?, respondido_em = ? WHERE id = ?", (novo, _agora(), cid))
    db.commit()
    if novo == "match":
        flash("💛 Deu match! A conversa tá em Conexões.")
        return redirect(url_for("main.conexoes") + "#conversas")
    flash("Correio recusado. Ninguém fica sabendo.")
    return redirect(url_for("main.correio"))


# ------------------------------------------------------------------ conversa
def _conversa_liberada(cid: int):
    c = carta_do_usuario(cid, g.uid)
    if c["status"] != "match":
        abort(404)
    return c


def hora_local(utc_texto: str) -> str:
    """'2027-06-24 21:05:00' (UTC, do SQLite) -> '18:05' em Campina Grande."""
    try:
        dt = datetime.strptime(utc_texto[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return ""
    return dt.astimezone(FUSO_CG).strftime("%H:%M")


def _mensagens_json(rows, uid):
    return [{"id": m["id"], "texto": m["texto"], "minha": m["autor"] == uid, "hora": hora_local(m["criado_em"]),
             "alerta": (m["alerta"] if m["autor"] != uid else None)} for m in rows]


@bp.get("/conversa/<int:cid>")
@requer_social
def conversa(cid):
    c = _conversa_liberada(cid)
    db = get_db()
    db.execute("UPDATE mensagens SET lida = 1 WHERE carta_id = ? AND autor != ?", (cid, g.uid))
    db.commit()
    msgs = db.execute("SELECT * FROM mensagens WHERE carta_id = ? ORDER BY id", (cid,)).fetchall()
    outro = _usuario(_outro(c, g.uid))
    return render_template("conversa.html", carta=c, outro=outro, outro_idade=idade(outro["nascimento"]),
                           mensagens=_mensagens_json(msgs, g.uid), carta_inicial_minha=c["de_user"] == g.uid)


@bp.post("/conversa/<int:cid>")
@requer_social
def mandar_mensagem(cid):
    _conversa_liberada(cid)
    texto = (request.form.get("texto") or "").strip()[:LIMITE_MENSAGEM]
    quer_json = request.accept_mimetypes.best == "application/json"
    if texto:
        db = get_db()
        trocadas = db.execute("SELECT COUNT(*) FROM mensagens WHERE carta_id = ?", (cid,)).fetchone()[0]
        if trocadas < seguranca.MENSAGENS_PARA_LIBERAR_CONTATO and seguranca.tem_contato_externo(texto):
            if quer_json:
                return jsonify(ok=False, erro=seguranca.AVISO_CONTATO), 400
            flash(seguranca.AVISO_CONTATO)
            return redirect(url_for("cartas.conversa", cid=cid) + "#fim")
        db.execute("INSERT INTO mensagens (carta_id, autor, texto, alerta) VALUES (?, ?, ?, ?)",
                   (cid, g.uid, texto, seguranca.alerta_de(texto)))
        db.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(ok=True)
    return redirect(url_for("cartas.conversa", cid=cid) + "#fim")


@bp.get("/conversa/<int:cid>/novas")
@requer_social
def novas(cid):
    _conversa_liberada(cid)
    depois = request.args.get("depois", default=0, type=int)
    db = get_db()
    rows = db.execute("SELECT * FROM mensagens WHERE carta_id = ? AND id > ? ORDER BY id", (cid, depois)).fetchall()
    db.execute("UPDATE mensagens SET lida = 1 WHERE carta_id = ? AND autor != ? AND id > ?", (cid, g.uid, depois))
    db.commit()
    return jsonify(mensagens=_mensagens_json(rows, g.uid))


# ------------------------------------------------------------------ segurança
@bp.post("/carta/<int:cid>/bloquear")
@requer_login
def bloquear(cid):
    c = carta_do_usuario(cid, g.uid)
    db = get_db()
    db.execute("INSERT OR IGNORE INTO bloqueios (user_id, bloqueado_id) VALUES (?, ?)", (g.uid, _outro(c, g.uid)))
    db.commit()
    flash("Pessoa bloqueada. Vocês não se veem mais no app.")
    return redirect(url_for("main.correio"))


@bp.route("/carta/<int:cid>/denunciar", methods=["GET", "POST"])
@requer_login
def denunciar(cid):
    c = carta_do_usuario(cid, g.uid)
    if request.method == "GET":
        return render_template("denunciar.html", carta=c, motivos=MOTIVOS_DENUNCIA)
    motivo = request.form.get("motivo")
    if motivo not in MOTIVOS:
        flash("Escolhe um motivo.")
        return redirect(url_for("cartas.denunciar", cid=cid))
    outro = _outro(c, g.uid)
    db = get_db()
    db.execute("INSERT INTO denuncias (denunciante, denunciado, carta_id, motivo, detalhe) VALUES (?, ?, ?, ?, ?)",
               (g.uid, outro, cid, motivo, (request.form.get("detalhe") or "").strip()[:500] or None))
    # quem denuncia também bloqueia
    db.execute("INSERT OR IGNORE INTO bloqueios (user_id, bloqueado_id) VALUES (?, ?)", (g.uid, outro))
    db.commit()
    flash("Denúncia enviada e pessoa bloqueada. Obrigado por cuidar do PP!")
    return redirect(url_for("main.correio"))
