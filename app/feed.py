"""Resenha do PP: posts, fotos de looks, reações e comentários dos participantes."""
from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, session, url_for

from .auth import IDADE_MINIMA_SOCIAL, idade, esta_logado, requer_login, requer_social
from .cartas import MOTIVOS, bloqueados, esta_suspenso, suspensos
from .db import get_db

bp = Blueprint("feed", __name__)

TIPOS = [
    ("agora", "🔥", "Acontecendo agora"),
    ("confissao", "🤫", "Confissão"),
    ("look", "📸", "Look da noite"),
    ("resenha", "😂", "Resenha e meme"),
    ("achados", "🔎", "Achados e perdidos"),
]
TIPOS_POR_ID = {t[0]: {"id": t[0], "emoji": t[1], "nome": t[2]} for t in TIPOS}
HORAS_AGORA = 4
LIMITE_TEXTO = 280  # igual ao X: post curto pra não pesar o feed
LIMITE_LEGENDA = 80
LIMITE_COMENTARIO = 280
POSTS_POR_HORA = 5
COMENTARIOS_POR_HORA = 30
DENUNCIAS_PARA_OCULTAR = 3
MAXIMO_FEED = 60
REACOES = {"coracao": ("❤️", "Amei"), "fogo": ("🔥", "Arrasou"), "aplauso": ("👏", "Aplausos")}
# As fotos ficam fora das consultas de listagem.
DADOS_POST = """p.*, u.nome, u.foto,
    EXISTS (SELECT 1 FROM look_fotos f WHERE f.post_id = p.id) AS tem_foto,
    (SELECT COUNT(*) FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id != p.autor) AS curtidas,
    (SELECT COUNT(*) FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id != p.autor AND c.reacao = 'fogo') AS fogo,
    (SELECT COUNT(*) FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id != p.autor AND c.reacao = 'aplauso') AS aplauso,
    (SELECT COUNT(*) FROM post_comentarios m WHERE m.post_id = p.id AND m.oculto = 0) AS comentarios,
    (SELECT c.reacao FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id = ? AND c.user_id != p.autor) AS minha_reacao"""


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


def listar(filtro: str = "recentes", *, publico: bool = False) -> list:
    agora = _sql(_agora_utc())
    where = ["p.oculto = 0", "(p.expira_em IS NULL OR p.expira_em > ?)"]
    params = [agora]
    if publico:
        where.append("p.publico = 1")
    if filtro in TIPOS_POR_ID:
        where.append("p.tipo = ?")
        params.append(filtro)
    ordem = "p.id DESC"
    if filtro == "look":
        ordem = "curtidas DESC, p.id DESC"
    if filtro == "curtidos":
        where.append("p.criado_em > ?")
        where.append("""EXISTS (SELECT 1 FROM post_curtidas c WHERE c.post_id = p.id AND c.user_id != p.autor)""")
        params.append(_sql(_agora_utc() - timedelta(days=7)))
        ordem = "curtidas DESC, p.id DESC"
    rows = get_db().execute(
        f"""SELECT {DADOS_POST}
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
            "tem_foto": r["tem_foto"], "curti": bool(r["minha_reacao"]), "minha_reacao": r["minha_reacao"],
            "reacoes": {"coracao": r["curtidas"] - r["fogo"] - r["aplauso"], "fogo": r["fogo"], "aplauso": r["aplauso"]}, "meu": r["autor"] == g.uid, "autor": _autor_visivel(r)}


def _post_visivel(pid: int):
    row = get_db().execute(
        f"""SELECT {DADOS_POST}
           FROM posts p JOIN usuarios u ON u.id = p.autor WHERE p.id = ?""", (g.uid, pid)).fetchone()
    if row is None or row["oculto"] or row["autor"] in _escondidos():
        abort(404)
    if row["expira_em"] and row["expira_em"] <= _sql(_agora_utc()):
        abort(404)
    return row


def mover_pro_bucket(pid: int, jpeg: bytes, mini: bytes) -> str | None:
    """Manda a foto (e a miniatura) do post pro bucket e tira do banco. Sem bucket ou com falha, fica no banco."""
    from . import armazenamento
    prefixo = f"posts/{pid}"
    foto, miniatura_ = armazenamento.chaves_post(prefixo)
    if not armazenamento.guardar({foto: (jpeg, "image/jpeg"), miniatura_: (mini, "image/webp")}):
        return None
    db = get_db()
    db.execute("UPDATE look_fotos SET chave = ?, jpeg = ?, mini = NULL WHERE post_id = ?", (prefixo, b"", pid))
    db.commit()
    return prefixo


def preparar_foto(arquivo):
    if not arquivo:
        return None
    try:
        dados = arquivo.read(3 * 1024 * 1024 + 1)
        if len(dados) > 3 * 1024 * 1024:
            return None
        with Image.open(BytesIO(dados), formats=("JPEG", "PNG", "WEBP")) as imagem:
            if imagem.width * imagem.height > 16000000:
                return None
            imagem.thumbnail((1280, 1600))
            foto = ImageOps.exif_transpose(imagem).convert("RGB")
            saida = BytesIO()
            foto.save(saida, format="JPEG", quality=85, exif=b"")
            return saida.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        return None


@bp.get("/resenha/post/<int:pid>/foto")
def foto_post(pid):
    row = _post_visivel(pid)
    if not row["publico"] and not feed_liberado():
        abort(404)
    from . import armazenamento
    from .imagens import miniatura, resposta_foto
    db = get_db()
    foto = db.execute("SELECT jpeg, mini, chave FROM look_fotos WHERE post_id = ?", (pid,)).fetchone()
    if foto is None:
        abort(404)
    quer_mini = request.args.get("tam") == "mini"
    prefixo = foto["chave"]
    if prefixo is None:
        mini = foto["mini"]
        if mini is None:  # foto de antes das miniaturas: gera uma vez
            mini = miniatura(foto["jpeg"])
            db.execute("UPDATE look_fotos SET mini = ? WHERE post_id = ?", (mini, pid))
            db.commit()
        prefixo = mover_pro_bucket(pid, bytes(foto["jpeg"]), bytes(mini))  # foto antiga vai pro bucket
        if prefixo is None:  # sem bucket: o app entrega como antes
            return resposta_foto(bytes(mini) if quer_mini else bytes(foto["jpeg"]),
                                 "image/webp" if quer_mini else "image/jpeg")
    inteira, pequena = armazenamento.chaves_post(prefixo)
    # o app já conferiu quem pode ver; a foto em si sai do bucket (sem custo de tráfego pro app)
    return redirect(armazenamento.link(pequena if quer_mini else inteira), code=302)


# ------------------------------------------------------------------ postar
@bp.post("/resenha/postar")
def postar():
    tipo = request.form.get("tipo")
    texto = (request.form.get("texto") or "").strip()
    if tipo not in TIPOS_POR_ID:
        flash("Escolhe o tipo do post.")
        return redirect(url_for("main.resenha"))
    if tipo == "look" and len(texto) > LIMITE_LEGENDA:
        flash(f"A legenda do look pode ter até {LIMITE_LEGENDA} caracteres.")
        return redirect(url_for("main.resenha", filtro="look"))
    if tipo != "look" and len(texto) < 3:
        flash("Escreve um pouquinho mais.")
        return redirect(url_for("main.resenha"))
    if not feed_liberado():
        session["rascunho_resenha"] = {"tipo": tipo, "texto": texto[:LIMITE_TEXTO]}
        participar = url_for("main.participar_resenha", filtro=tipo if tipo in ("look", "achados") else "recentes")
        if not esta_logado():
            return redirect(url_for("auth.entrar", proximo=participar))
        return redirect(participar)
    db = get_db()
    na_hora = db.execute("SELECT COUNT(*) FROM posts WHERE autor = ? AND criado_em > ?",
                         (g.uid, _sql(_agora_utc() - timedelta(hours=1)))).fetchone()[0]
    if na_hora >= POSTS_POR_HORA:
        flash(f"Calma! O limite é {POSTS_POR_HORA} posts por hora.")
        return redirect(url_for("main.resenha"))
    expira = _sql(_agora_utc() + timedelta(hours=HORAS_AGORA)) if tipo == "agora" else None
    foto = None
    arquivo = request.files.get("foto")
    if tipo == "look" or (tipo == "achados" and arquivo):
        foto = preparar_foto(arquivo)
        if foto is None:
            flash("Escolhe uma foto JPG, PNG ou WebP de até 3 MB e 16 megapixels.")
            return redirect(url_for("main.resenha", filtro=tipo))
    post = db.execute("INSERT INTO posts (autor, tipo, texto, expira_em, publico) VALUES (?, ?, ?, ?, 1)",
               (g.uid, tipo, texto[:LIMITE_TEXTO], expira))
    if foto:
        from .imagens import miniatura
        mini = miniatura(foto)
        db.execute("INSERT INTO look_fotos (post_id, jpeg, mini) VALUES (?, ?, ?)", (post.lastrowid, foto, mini))
    db.commit()
    if foto:
        mover_pro_bucket(post.lastrowid, foto, mini)
    session.pop("rascunho_resenha", None)
    flash("Postado! " + ("Some sozinho em 4 horas." if tipo == "agora"
                         else "Ninguém vê que foi tu." if tipo == "confissao" else "A galera já pode ver."))
    return redirect(url_for("main.resenha", filtro=tipo if tipo in ("look", "achados") else None))


@bp.post("/resenha/post/<int:pid>/apagar")
@requer_login
def apagar(pid):
    from . import armazenamento
    db = get_db()
    foto = db.execute("SELECT chave FROM look_fotos WHERE post_id = ?", (pid,)).fetchone()
    if not db.execute("DELETE FROM posts WHERE id = ? AND autor = ?", (pid, g.uid)).rowcount:
        abort(404)
    db.commit()
    armazenamento.apagar(armazenamento.chaves_post(foto["chave"] if foto else None))
    flash("Post apagado.")
    return redirect(url_for("main.resenha"))


@bp.post("/resenha/post/<int:pid>/curtir")
@requer_social
def curtir(pid):
    post = _post_visivel(pid)
    if post["autor"] == g.uid:
        abort(403)
    reacao = request.form.get("reacao", "coracao")
    if reacao not in REACOES or (post["tipo"] != "look" and reacao != "coracao"):
        abort(400)
    db = get_db()
    removida = db.execute("DELETE FROM post_curtidas WHERE user_id = ? AND post_id = ? AND reacao = ?",
                          (g.uid, pid, reacao))
    if not removida.rowcount:
        db.execute("""INSERT INTO post_curtidas (user_id, post_id, reacao) VALUES (?, ?, ?)
                      ON CONFLICT(user_id, post_id) DO UPDATE SET reacao = excluded.reacao""", (g.uid, pid, reacao))
    db.commit()
    voltar = request.form.get("voltar", "")
    if voltar == "post":
        return redirect(url_for("feed.post", pid=pid))
    return redirect(url_for("main.resenha", filtro=request.form.get("filtro") or None) + f"#post-{pid}")


# ------------------------------------------------------------------ post e comentários
def feed_liberado() -> bool:
    """O feed completo (e cada post com comentários) é do Passe."""
    from .passe import tem_passe
    anos = idade(g.usuario["nascimento"])
    return esta_logado() and tem_passe() and anos is not None and anos >= IDADE_MINIMA_SOCIAL and not esta_suspenso(g.uid)


@bp.get("/resenha/post/<int:pid>")
@requer_social
def post(pid):
    row = _post_visivel(pid)
    fora = _escondidos()
    coms = get_db().execute(
        """SELECT m.*, u.nome, u.foto FROM post_comentarios m JOIN usuarios u ON u.id = m.autor
           WHERE m.post_id = ? AND m.oculto = 0 ORDER BY m.id""", (pid,)).fetchall()
    comentarios = [{"id": c["id"], "texto": c["texto"], "nome": c["nome"], "foto": c["foto"],
                    "quando": ha_quanto(c["criado_em"]), "meu": c["autor"] == g.uid}
                   for c in coms if c["autor"] not in fora]
    return render_template("post.html", p=_montar(row), opcoes_reacao=REACOES, comentarios=comentarios, motivos=list(MOTIVOS.items()))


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
