"""Resenha do PP: feed da galera (só texto por enquanto).

- Ver é livre; postar, curtir, comentar e denunciar exigem conta.
- "Acontecendo agora" some sozinho depois de 4 horas.
- Confissão aparece como anônima para os outros (o app guarda quem postou, para moderar).
- 3 denúncias de pessoas diferentes escondem o post/comentário até revisão.
- Quem eu bloqueei (ou me bloqueou) e contas suspensas não aparecem no meu feed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .auth import esta_logado, requer_login, requer_social
from .cartas import MOTIVOS, bloqueados, suspensos
from .db import get_db

bp = Blueprint("feed", __name__)

TIPOS = [
    ("agora", "🔥", "Acontecendo agora"),
    ("confissao", "🤫", "Confissão"),
    ("resenha", "😂", "Resenha / meme"),
    ("look", "📸", "Look da noite"),
    ("achados", "🔎", "Achados e perdidos"),
]
TIPOS_POR_ID = {t[0]: {"id": t[0], "emoji": t[1], "nome": t[2]} for t in TIPOS}
HORAS_AGORA = 4
LIMITE_TEXTO = 400
LIMITE_COMENTARIO = 300
POSTS_POR_HORA = 5
COMENTARIOS_POR_HORA = 30
DENUNCIAS_PARA_OCULTAR = 3
MAXIMO_FEED = 60
PREVIA = 1  # quem não tem Passe vê só o primeiro post


def _agora_utc() -> datetime:
    return datetime.now(timezone.utc)


def _sql(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def ha_quanto(utc_texto: str) -> str:
    try:
        dt = datetime.strptime(utc_texto[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return ""
    s = int((_agora_utc() - dt).total_seconds())
    if s < 60:
        return "agora"
    if s < 3600:
        return f"há {s // 60} min"
    if s < 86400:
        return f"há {s // 3600} h"
    dias = s // 86400
    return "ontem" if dias == 1 else f"há {dias} dias"


def _escondidos() -> set:
    return bloqueados(g.uid) | suspensos()


def _autor_visivel(row) -> dict:
    """Confissão: ninguém vê quem foi (nem o nome vai pro HTML), só a própria pessoa."""
    if row["tipo"] == "confissao":
        return {"nome": "Anônimo(a)", "foto": None, "anonimo": True}
    return {"nome": row["nome"], "foto": row["foto"], "anonimo": False}


def listar(filtro: str = "recentes") -> list:
    agora = _sql(_agora_utc())
    where = ["p.oculto = 0", "(p.expira_em IS NULL OR p.expira_em > ?)"]
    params = [agora]
    if filtro in TIPOS_POR_ID:
        where.append("p.tipo = ?")
        params.append(filtro)
    ordem = "p.id DESC"
    if filtro == "curtidos":
        where.append("p.criado_em > ?")
        params.append(_sql(_agora_utc() - timedelta(days=7)))
        ordem = "curtidas DESC, p.id DESC"
    rows = get_db().execute(
        f"""SELECT p.*, u.nome, u.foto,
                   (SELECT COUNT(*) FROM post_curtidas c WHERE c.post_id = p.id) AS curtidas,
                   (SELECT COUNT(*) FROM post_comentarios m WHERE m.post_id = p.id AND m.oculto = 0) AS comentarios,
                   EXISTS (SELECT 1 FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id = ?) AS curti
            FROM posts p JOIN usuarios u ON u.id = p.autor
            WHERE {' AND '.join(where)} ORDER BY {ordem} LIMIT ?""",
        [g.uid, *params, MAXIMO_FEED * 2]).fetchall()
    fora = _escondidos()
    posts = []
    for r in rows:
        if r["autor"] in fora:
            continue
        posts.append(_montar(r))
        if len(posts) >= MAXIMO_FEED:
            break
    return posts


def _montar(r) -> dict:
    return {"id": r["id"], "tipo": TIPOS_POR_ID.get(r["tipo"], TIPOS_POR_ID["resenha"]), "texto": r["texto"],
            "quando": ha_quanto(r["criado_em"]), "curtidas": r["curtidas"], "comentarios": r["comentarios"],
            "curti": bool(r["curti"]), "meu": r["autor"] == g.uid, "autor": _autor_visivel(r)}


def _post_visivel(pid: int):
    row = get_db().execute(
        """SELECT p.*, u.nome, u.foto,
                  (SELECT COUNT(*) FROM post_curtidas c WHERE c.post_id = p.id) AS curtidas,
                  (SELECT COUNT(*) FROM post_comentarios m WHERE m.post_id = p.id AND m.oculto = 0) AS comentarios,
                  EXISTS (SELECT 1 FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id = ?) AS curti
           FROM posts p JOIN usuarios u ON u.id = p.autor WHERE p.id = ?""", (g.uid, pid)).fetchone()
    if row is None or row["oculto"] or row["autor"] in _escondidos():
        abort(404)
    if row["expira_em"] and row["expira_em"] <= _sql(_agora_utc()):
        abort(404)
    return row


# ------------------------------------------------------------------ postar
@bp.post("/resenha/postar")
@requer_social
def postar():
    tipo = request.form.get("tipo")
    texto = (request.form.get("texto") or "").strip()
    if tipo not in TIPOS_POR_ID:
        flash("Escolhe o tipo do post.")
        return redirect(url_for("main.resenha"))
    if len(texto) < 3:
        flash("Escreve um pouquinho mais.")
        return redirect(url_for("main.resenha"))
    db = get_db()
    na_hora = db.execute("SELECT COUNT(*) FROM posts WHERE autor = ? AND criado_em > ?",
                         (g.uid, _sql(_agora_utc() - timedelta(hours=1)))).fetchone()[0]
    if na_hora >= POSTS_POR_HORA:
        flash(f"Calma! O limite é {POSTS_POR_HORA} posts por hora.")
        return redirect(url_for("main.resenha"))
    expira = _sql(_agora_utc() + timedelta(hours=HORAS_AGORA)) if tipo == "agora" else None
    db.execute("INSERT INTO posts (autor, tipo, texto, expira_em) VALUES (?, ?, ?, ?)",
               (g.uid, tipo, texto[:LIMITE_TEXTO], expira))
    db.commit()
    flash("Postado! " + ("Some sozinho em 4 horas." if tipo == "agora"
                         else "Ninguém vê que foi tu." if tipo == "confissao" else "A galera já pode ver."))
    return redirect(url_for("main.resenha"))


@bp.post("/resenha/post/<int:pid>/apagar")
@requer_login
def apagar(pid):
    db = get_db()
    if not db.execute("DELETE FROM posts WHERE id = ? AND autor = ?", (pid, g.uid)).rowcount:
        abort(404)
    db.commit()
    flash("Post apagado.")
    return redirect(url_for("main.resenha"))


@bp.post("/resenha/post/<int:pid>/curtir")
@requer_social
def curtir(pid):
    _post_visivel(pid)
    db = get_db()
    if not db.execute("DELETE FROM post_curtidas WHERE user_id = ? AND post_id = ?", (g.uid, pid)).rowcount:
        db.execute("INSERT INTO post_curtidas (user_id, post_id) VALUES (?, ?)", (g.uid, pid))
    db.commit()
    voltar = request.form.get("voltar", "")
    if voltar == "post":
        return redirect(url_for("feed.post", pid=pid))
    return redirect(url_for("main.resenha", filtro=request.form.get("filtro") or None) + f"#post-{pid}")


# ------------------------------------------------------------------ post e comentários
def feed_liberado() -> bool:
    """O feed completo (e cada post com comentários) é do Passe."""
    from .passe import tem_passe
    return esta_logado() and tem_passe()


@bp.get("/resenha/post/<int:pid>")
def post(pid):
    if not feed_liberado():
        flash("Os comentários e o feed completo são do Passe do PP.")
        return redirect(url_for("passe.pagina") if esta_logado()
                        else url_for("auth.entrar", proximo=url_for("passe.pagina")))
    row = _post_visivel(pid)
    fora = _escondidos()
    coms = get_db().execute(
        """SELECT m.*, u.nome, u.foto FROM post_comentarios m JOIN usuarios u ON u.id = m.autor
           WHERE m.post_id = ? AND m.oculto = 0 ORDER BY m.id""", (pid,)).fetchall()
    comentarios = [{"id": c["id"], "texto": c["texto"], "nome": c["nome"], "foto": c["foto"],
                    "quando": ha_quanto(c["criado_em"]), "meu": c["autor"] == g.uid}
                   for c in coms if c["autor"] not in fora]
    return render_template("post.html", p=_montar(row), comentarios=comentarios, motivos=list(MOTIVOS.items()))


@bp.post("/resenha/post/<int:pid>/comentar")
@requer_social
def comentar(pid):
    _post_visivel(pid)
    texto = (request.form.get("texto") or "").strip()[:LIMITE_COMENTARIO]
    if texto:
        db = get_db()
        na_hora = db.execute("SELECT COUNT(*) FROM post_comentarios WHERE autor = ? AND criado_em > ?",
                             (g.uid, _sql(_agora_utc() - timedelta(hours=1)))).fetchone()[0]
        if na_hora >= COMENTARIOS_POR_HORA:
            flash("Muitos comentários seguidos. Respira e volta daqui a pouco!")
        else:
            db.execute("INSERT INTO post_comentarios (post_id, autor, texto) VALUES (?, ?, ?)", (pid, g.uid, texto))
            db.commit()
    return redirect(url_for("feed.post", pid=pid) + "#comentarios")


@bp.post("/resenha/comentario/<int:cid>/apagar")
@requer_login
def apagar_comentario(cid):
    db = get_db()
    c = db.execute("SELECT post_id FROM post_comentarios WHERE id = ? AND autor = ?", (cid, g.uid)).fetchone()
    if c is None:
        abort(404)
    db.execute("DELETE FROM post_comentarios WHERE id = ?", (cid,))
    db.commit()
    return redirect(url_for("feed.post", pid=c["post_id"]) + "#comentarios")


# ------------------------------------------------------------------ denúncias
@bp.post("/resenha/<alvo>/<int:aid>/denunciar")
@requer_login
def denunciar(alvo, aid):
    if alvo not in ("post", "comentario"):
        abort(404)
    motivo = request.form.get("motivo")
    if motivo not in MOTIVOS:
        abort(400)
    db = get_db()
    tabela = "posts" if alvo == "post" else "post_comentarios"
    row = db.execute(f"SELECT * FROM {tabela} WHERE id = ? AND oculto = 0", (aid,)).fetchone()
    if row is None or row["autor"] == g.uid:
        abort(404)
    db.execute("INSERT OR IGNORE INTO conteudo_denuncias (denunciante, alvo_tipo, alvo_id, motivo) VALUES (?, ?, ?, ?)",
               (g.uid, alvo, aid, motivo))
    total = db.execute("""SELECT COUNT(DISTINCT denunciante) FROM conteudo_denuncias
                          WHERE alvo_tipo = ? AND alvo_id = ? AND resolvida_em IS NULL""", (alvo, aid)).fetchone()[0]
    if total >= DENUNCIAS_PARA_OCULTAR:
        db.execute(f"UPDATE {tabela} SET oculto = 1 WHERE id = ?", (aid,))
    # registra também na lista geral de denúncias da pessoa (conta para suspensão)
    db.execute("INSERT INTO denuncias (denunciante, denunciado, motivo, detalhe) VALUES (?, ?, ?, ?)",
               (g.uid, row["autor"], motivo, f"Resenha ({alvo}): {row['texto'][:400]}"))
    db.execute("INSERT OR IGNORE INTO bloqueios (user_id, bloqueado_id) VALUES (?, ?)", (g.uid, row["autor"]))
    db.commit()
    flash("Denúncia enviada. Tu não vê mais nada dessa pessoa.")
    destino = url_for("main.resenha") if alvo == "post" else url_for("feed.post", pid=row["post_id"])
    return redirect(destino)
