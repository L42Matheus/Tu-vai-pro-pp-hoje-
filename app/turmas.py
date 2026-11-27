"""Bora junto? Turmas pros shows, passeios e rotas, com chat entre membros.

- Ver a lista e a página de uma turma é livre.
- Entrar, criar, ver os membros e conversar exige a parte social (login + Passe + 18+).
- Quem criou a turma pode remover membros (e quem foi removido não volta).
- Mensagens de quem eu bloqueei ou de contas suspensas não aparecem pra mim.
"""
from __future__ import annotations

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import esta_logado, idade, requer_social
from .cartas import MOTIVOS, MOTIVOS_DENUNCIA, bloqueados, hora_local, suspensos
from .db import get_db
from .passe import tem_passe

bp = Blueprint("turmas", __name__)
LIMITE_MENSAGEM = 500


def _grupo(gid: int):
    gr = get_db().execute("SELECT * FROM grupos WHERE id = ?", (gid,)).fetchone()
    if gr is None:
        abort(404)
    return gr


def _sou_membro(gid: int) -> bool:
    return get_db().execute("SELECT 1 FROM grupo_membros WHERE grupo_id = ? AND user_id = ?",
                            (gid, g.uid)).fetchone() is not None


def _membro_ou_404(gid: int):
    gr = _grupo(gid)
    if not _sou_membro(gid):
        abort(404)
    return gr


def _escondidos() -> set:
    return bloqueados(g.uid) | suspensos()


def _membros(gid: int) -> list:
    rows = get_db().execute(
        """SELECT u.id, u.nome, u.foto, u.cidade, u.nascimento FROM grupo_membros m
           JOIN usuarios u ON u.id = m.user_id WHERE m.grupo_id = ? ORDER BY u.nome""", (gid,)).fetchall()
    fora = _escondidos()
    return [{**dict(r), "idade": idade(r["nascimento"])} for r in rows if r["id"] not in fora]


def _mensagens(gid: int, depois: int = 0) -> list:
    rows = get_db().execute(
        """SELECT gm.id, gm.texto, gm.autor, gm.criado_em, u.nome, u.foto FROM grupo_mensagens gm
           JOIN usuarios u ON u.id = gm.autor WHERE gm.grupo_id = ? AND gm.id > ? ORDER BY gm.id""",
        (gid, depois)).fetchall()
    fora = _escondidos()
    return [{"id": r["id"], "texto": r["texto"], "minha": r["autor"] == g.uid, "nome": r["nome"],
             "foto": r["foto"], "hora": hora_local(r["criado_em"])} for r in rows if r["autor"] not in fora]


# ------------------------------------------------------------------ lista, entrar, criar
@bp.get("/bora-junto")
def lista():
    grupos = get_db().execute(
        """SELECT gr.*, COUNT(m.user_id) AS participantes, MAX(m.user_id = ?) AS sou_membro
           FROM grupos gr LEFT JOIN grupo_membros m ON m.grupo_id = gr.id
           GROUP BY gr.id ORDER BY sou_membro DESC, gr.patrocinado DESC, participantes DESC, gr.id DESC""",
        (g.uid,)).fetchall()
    return render_template("bora_junto.html", grupos=grupos)


@bp.get("/bora-junto/<int:gid>")
def turma(gid):
    gr = _grupo(gid)
    membro = _sou_membro(gid)
    total = get_db().execute("SELECT COUNT(*) FROM grupo_membros WHERE grupo_id = ?", (gid,)).fetchone()[0]
    social = esta_logado() and tem_passe()
    return render_template(
        "turma.html", gr=gr, membro=membro, total=total, sou_criador=gr["criador"] == g.uid,
        membros=_membros(gid) if membro else [], mensagens=_mensagens(gid) if membro else [],
        social=social, motivos=MOTIVOS_DENUNCIA)


@bp.post("/bora-junto/<int:gid>/entrar")
@requer_social
def entrar(gid):
    _grupo(gid)
    db = get_db()
    if _sou_membro(gid):
        db.execute("DELETE FROM grupo_membros WHERE user_id = ? AND grupo_id = ?", (g.uid, gid))
        db.commit()
        flash("Tu saiu da turma.")
        return redirect(url_for("turmas.lista"))
    if db.execute("SELECT 1 FROM grupo_removidos WHERE grupo_id = ? AND user_id = ?", (gid, g.uid)).fetchone():
        flash("Tu não pode entrar nessa turma.")
        return redirect(url_for("turmas.lista"))
    db.execute("INSERT INTO grupo_membros (user_id, grupo_id) VALUES (?, ?)", (g.uid, gid))
    db.commit()
    flash("Tu entrou na turma! Dá um oi pra galera.")
    return redirect(url_for("turmas.turma", gid=gid))


@bp.post("/bora-junto/criar")
@requer_social
def criar():
    f = request.form
    nome = (f.get("nome") or "").strip()[:60]
    if not nome:
        flash("Dá um nome pra turma.")
        return redirect(url_for("turmas.lista"))
    db = get_db()
    cur = db.execute(
        "INSERT INTO grupos (nome, descricao, quando, onde, criador, criado_em) VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
        (nome, (f.get("descricao") or "").strip()[:140] or "Bora junto!",
         (f.get("quando") or "").strip()[:60] or None, (f.get("onde") or "").strip()[:80] or None, g.uid))
    db.execute("INSERT INTO grupo_membros (user_id, grupo_id) VALUES (?, ?)", (g.uid, cur.lastrowid))
    db.commit()
    flash("Turma criada! Chama a galera.")
    return redirect(url_for("turmas.turma", gid=cur.lastrowid))


# ------------------------------------------------------------------ chat da turma
@bp.post("/bora-junto/<int:gid>/mensagem")
@requer_social
def mensagem(gid):
    _membro_ou_404(gid)
    texto = (request.form.get("texto") or "").strip()[:LIMITE_MENSAGEM]
    if texto:
        db = get_db()
        db.execute("INSERT INTO grupo_mensagens (grupo_id, autor, texto) VALUES (?, ?, ?)", (gid, g.uid, texto))
        db.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(ok=True)
    return redirect(url_for("turmas.turma", gid=gid) + "#fim")


@bp.get("/bora-junto/<int:gid>/novas")
@requer_social
def novas(gid):
    _membro_ou_404(gid)
    return jsonify(mensagens=_mensagens(gid, request.args.get("depois", default=0, type=int)))


# ------------------------------------------------------------------ moderação
@bp.post("/bora-junto/<int:gid>/remover/<uid>")
@requer_social
def remover(gid, uid):
    gr = _grupo(gid)
    if gr["criador"] != g.uid or uid == g.uid:
        abort(403)
    db = get_db()
    db.execute("DELETE FROM grupo_membros WHERE grupo_id = ? AND user_id = ?", (gid, uid))
    db.execute("INSERT OR IGNORE INTO grupo_removidos (grupo_id, user_id) VALUES (?, ?)", (gid, uid))
    db.commit()
    flash("Pessoa removida da turma.")
    return redirect(url_for("turmas.turma", gid=gid))


@bp.post("/bora-junto/mensagem/<int:mid>/denunciar")
@requer_social
def denunciar(mid):
    db = get_db()
    m = db.execute("SELECT gm.*, gr.nome AS turma FROM grupo_mensagens gm JOIN grupos gr ON gr.id = gm.grupo_id "
                   "WHERE gm.id = ?", (mid,)).fetchone()
    if m is None or not _sou_membro(m["grupo_id"]) or m["autor"] == g.uid:
        abort(404)
    motivo = request.form.get("motivo")
    if motivo not in MOTIVOS:
        abort(400)
    db.execute("INSERT INTO denuncias (denunciante, denunciado, motivo, detalhe) VALUES (?, ?, ?, ?)",
               (g.uid, m["autor"], motivo, f"Turma '{m['turma']}': {m['texto'][:400]}"))
    db.execute("INSERT OR IGNORE INTO bloqueios (user_id, bloqueado_id) VALUES (?, ?)", (g.uid, m["autor"]))
    db.commit()
    flash("Denúncia enviada e pessoa bloqueada. Tu não vê mais as mensagens dela.")
    return redirect(url_for("turmas.turma", gid=m["grupo_id"]))
