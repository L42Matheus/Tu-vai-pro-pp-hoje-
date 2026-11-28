"""Bora junto? Turmas pros shows, passeios e rotas, com chat entre membros.

- Ver a lista e a página de uma turma é livre.
- Entrar, criar, ver os membros e conversar exige a parte social (login + Passe + 18+).
- Turma aberta: entra direto. Turma com aprovação: a pessoa responde o questionário
  (até 3 perguntas) e os administradores aprovam ou recusam. Recusado pode pedir de
  novo depois de 24 horas.
- Quem criou é administrador e pode tornar outros membros administradores.
- Administradores removem membros (quem foi removido não volta); quem criou não sai nem é removido.
- Mensagens de quem eu bloqueei ou de contas suspensas não aparecem pra mim.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import esta_logado, idade, requer_social
from .cartas import MOTIVOS, MOTIVOS_DENUNCIA, bloqueados, hora_local, suspensos
from . import seguranca
from .db import get_db
from .passe import tem_passe

bp = Blueprint("turmas", __name__)
LIMITE_MENSAGEM = 500
MAX_PERGUNTAS = 3
LIMITE_RESPOSTA = 300
HORAS_PARA_PEDIR_DE_NOVO = 24


def perguntas_de(gr) -> list:
    try:
        lista = json.loads(gr["perguntas"] or "[]")
    except (ValueError, TypeError, IndexError, KeyError):
        return []
    return [str(q) for q in lista][:MAX_PERGUNTAS]


def _eh_admin(gr, uid: str) -> bool:
    if gr["criador"] == uid:
        return True
    row = get_db().execute("SELECT papel FROM grupo_membros WHERE grupo_id = ? AND user_id = ?",
                           (gr["id"], uid)).fetchone()
    return bool(row) and row["papel"] == "admin"


def _meu_pedido(gid: int):
    return get_db().execute("SELECT * FROM grupo_pedidos WHERE grupo_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1",
                            (gid, g.uid)).fetchone()


def _pode_pedir(pedido) -> bool:
    if pedido is None or pedido["status"] == "aprovado":
        return True
    if pedido["status"] == "pendente":
        return False
    limite = datetime.now(timezone.utc) - timedelta(hours=HORAS_PARA_PEDIR_DE_NOVO)
    return (pedido["decidido_em"] or "") < limite.strftime("%Y-%m-%d %H:%M:%S")


def _removido(gid: int) -> bool:
    return get_db().execute("SELECT 1 FROM grupo_removidos WHERE grupo_id = ? AND user_id = ?",
                            (gid, g.uid)).fetchone() is not None


def pedidos_para_mim(uid: str) -> int:
    """Pedidos pendentes nas turmas em que sou administrador (vai pro sino)."""
    return get_db().execute(
        """SELECT COUNT(*) FROM grupo_pedidos p JOIN grupos gr ON gr.id = p.grupo_id
           WHERE p.status = 'pendente' AND (gr.criador = ? OR EXISTS (
               SELECT 1 FROM grupo_membros m WHERE m.grupo_id = gr.id AND m.user_id = ? AND m.papel = 'admin'))""",
        (uid, uid)).fetchone()[0]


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
        """SELECT u.id, u.nome, u.foto, u.cidade, u.nascimento, m.papel FROM grupo_membros m
           JOIN usuarios u ON u.id = m.user_id WHERE m.grupo_id = ? ORDER BY m.papel = 'admin' DESC, u.nome""",
        (gid,)).fetchall()
    fora = _escondidos()
    return [{**dict(r), "idade": idade(r["nascimento"])} for r in rows if r["id"] not in fora]


def _mensagens(gid: int, depois: int = 0) -> list:
    rows = get_db().execute(
        """SELECT gm.id, gm.texto, gm.autor, gm.criado_em, gm.alerta, u.nome, u.foto FROM grupo_mensagens gm
           JOIN usuarios u ON u.id = gm.autor WHERE gm.grupo_id = ? AND gm.id > ? ORDER BY gm.id""",
        (gid, depois)).fetchall()
    fora = _escondidos()
    return [{"id": r["id"], "texto": r["texto"], "minha": r["autor"] == g.uid, "nome": r["nome"],
             "foto": r["foto"], "hora": hora_local(r["criado_em"]),
             "alerta": r["alerta"] if r["autor"] != g.uid else None} for r in rows if r["autor"] not in fora]


# ------------------------------------------------------------------ lista, entrar, criar
@bp.get("/bora-junto")
def lista():
    grupos = get_db().execute(
        """SELECT gr.*, COUNT(m.user_id) AS participantes, MAX(m.user_id = ?) AS sou_membro,
                  (SELECT status FROM grupo_pedidos p WHERE p.grupo_id = gr.id AND p.user_id = ?
                   ORDER BY p.id DESC LIMIT 1) AS meu_pedido
           FROM grupos gr LEFT JOIN grupo_membros m ON m.grupo_id = gr.id
           GROUP BY gr.id ORDER BY sou_membro DESC, gr.patrocinado DESC, participantes DESC, gr.id DESC""",
        (g.uid, g.uid)).fetchall()
    return render_template("bora_junto.html", grupos=grupos)


@bp.get("/bora-junto/<int:gid>")
def turma(gid):
    gr = _grupo(gid)
    membro = _sou_membro(gid)
    total = get_db().execute("SELECT COUNT(*) FROM grupo_membros WHERE grupo_id = ?", (gid,)).fetchone()[0]
    social = esta_logado() and tem_passe()
    admin = membro and _eh_admin(gr, g.uid)
    meu = None if membro else _meu_pedido(gid)
    return render_template(
        "turma.html", gr=gr, membro=membro, total=total, sou_criador=gr["criador"] == g.uid, sou_admin=admin,
        membros=_membros(gid) if membro else [], mensagens=_mensagens(gid) if membro else [],
        pedidos=_pedidos_pendentes(gr) if admin else [], meu_pedido=meu, pode_pedir=_pode_pedir(meu),
        removido=_removido(gid), perguntas=perguntas_de(gr), social=social, motivos=MOTIVOS_DENUNCIA)


def _pedidos_pendentes(gr) -> list:
    rows = get_db().execute(
        """SELECT p.*, u.nome, u.foto, u.cidade, u.bio, u.nascimento FROM grupo_pedidos p
           JOIN usuarios u ON u.id = p.user_id WHERE p.grupo_id = ? AND p.status = 'pendente' ORDER BY p.id""",
        (gr["id"],)).fetchall()
    perguntas = perguntas_de(gr)
    fora = _escondidos()
    pedidos = []
    for r in rows:
        if r["user_id"] in fora:
            continue
        try:
            respostas = json.loads(r["respostas"])
        except ValueError:
            respostas = []
        interesses = [i["interesse"] for i in get_db().execute(
            "SELECT interesse FROM interesses WHERE user_id = ?", (r["user_id"],))]
        pedidos.append({"id": r["id"], "nome": r["nome"], "foto": r["foto"], "cidade": r["cidade"], "bio": r["bio"],
                        "idade": idade(r["nascimento"]), "interesses": interesses,
                        "qa": list(zip(perguntas, respostas))})
    return pedidos


@bp.post("/bora-junto/<int:gid>/entrar")
@requer_social
def entrar(gid):
    gr = _grupo(gid)
    db = get_db()
    if _sou_membro(gid):
        if gr["criador"] == g.uid:
            flash("Quem criou a turma não pode sair dela.")
            return redirect(url_for("turmas.turma", gid=gid))
        db.execute("DELETE FROM grupo_membros WHERE user_id = ? AND grupo_id = ?", (g.uid, gid))
        db.commit()
        flash("Tu saiu da turma.")
        return redirect(url_for("turmas.lista"))
    if _removido(gid):
        flash("Tu não pode entrar nessa turma.")
        return redirect(url_for("turmas.lista"))
    if gr["aprovacao"]:
        return redirect(url_for("turmas.pedir", gid=gid))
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
    aprovacao = 1 if f.get("acesso", "aprovacao") == "aprovacao" else 0
    perguntas = [q.strip()[:120] for q in f.getlist("pergunta") if q.strip()][:MAX_PERGUNTAS] if aprovacao else []
    db = get_db()
    cur = db.execute(
        """INSERT INTO grupos (nome, descricao, quando, onde, criador, criado_em, aprovacao, perguntas)
           VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?)""",
        (nome, (f.get("descricao") or "").strip()[:140] or "Bora junto!",
         (f.get("quando") or "").strip()[:60] or None, (f.get("onde") or "").strip()[:80] or None, g.uid,
         aprovacao, json.dumps(perguntas, ensure_ascii=False)))
    db.execute("INSERT INTO grupo_membros (user_id, grupo_id, papel) VALUES (?, ?, 'admin')", (g.uid, cur.lastrowid))
    db.commit()
    flash("Turma criada! Chama a galera.")
    return redirect(url_for("turmas.turma", gid=cur.lastrowid))


# ------------------------------------------------------------------ pedidos e questionário
@bp.route("/bora-junto/<int:gid>/pedir", methods=["GET", "POST"])
@requer_social
def pedir(gid):
    gr = _grupo(gid)
    if _sou_membro(gid):
        return redirect(url_for("turmas.turma", gid=gid))
    if not gr["aprovacao"]:
        return redirect(url_for("turmas.turma", gid=gid))
    if _removido(gid):
        flash("Tu não pode entrar nessa turma.")
        return redirect(url_for("turmas.lista"))
    meu = _meu_pedido(gid)
    if not _pode_pedir(meu):
        flash("Teu pedido já tá com os administradores." if meu["status"] == "pendente"
              else f"Teu pedido foi recusado. Dá pra pedir de novo {HORAS_PARA_PEDIR_DE_NOVO}h depois.")
        return redirect(url_for("turmas.turma", gid=gid))
    perguntas = perguntas_de(gr)
    if request.method == "GET":
        return render_template("pedir_turma.html", gr=gr, perguntas=perguntas)
    respostas = [(request.form.get(f"resposta_{i}") or "").strip()[:LIMITE_RESPOSTA] for i in range(len(perguntas))]
    if any(not r for r in respostas):
        flash("Responde todas as perguntas pra mandar o pedido.")
        return render_template("pedir_turma.html", gr=gr, perguntas=perguntas, respostas=respostas)
    db = get_db()
    db.execute("INSERT INTO grupo_pedidos (grupo_id, user_id, respostas) VALUES (?, ?, ?)",
               (gid, g.uid, json.dumps(respostas, ensure_ascii=False)))
    db.commit()
    flash("Pedido enviado! Os administradores da turma vão avaliar.")
    return redirect(url_for("turmas.turma", gid=gid))


@bp.post("/bora-junto/<int:gid>/pedido/<int:pid>/<acao>")
@requer_social
def decidir(gid, pid, acao):
    if acao not in ("aprovar", "recusar"):
        abort(404)
    gr = _grupo(gid)
    if not (_sou_membro(gid) and _eh_admin(gr, g.uid)):
        abort(403)
    db = get_db()
    pedido = db.execute("SELECT * FROM grupo_pedidos WHERE id = ? AND grupo_id = ? AND status = 'pendente'",
                        (pid, gid)).fetchone()
    if pedido is None:
        abort(404)
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    novo = "aprovado" if acao == "aprovar" else "recusado"
    db.execute("UPDATE grupo_pedidos SET status = ?, decidido_em = ?, decidido_por = ? WHERE id = ?",
               (novo, agora, g.uid, pid))
    if novo == "aprovado":
        db.execute("INSERT OR IGNORE INTO grupo_membros (user_id, grupo_id) VALUES (?, ?)", (pedido["user_id"], gid))
    db.commit()
    flash("Pedido aprovado! A pessoa já tá na turma." if novo == "aprovado" else "Pedido recusado.")
    return redirect(url_for("turmas.turma", gid=gid) + "#pedidos")


@bp.post("/bora-junto/<int:gid>/admin/<uid>")
@requer_social
def alternar_admin(gid, uid):
    gr = _grupo(gid)
    if gr["criador"] != g.uid or uid == g.uid:
        abort(403)
    db = get_db()
    m = db.execute("SELECT papel FROM grupo_membros WHERE grupo_id = ? AND user_id = ?", (gid, uid)).fetchone()
    if m is None:
        abort(404)
    novo = "membro" if m["papel"] == "admin" else "admin"
    db.execute("UPDATE grupo_membros SET papel = ? WHERE grupo_id = ? AND user_id = ?", (novo, gid, uid))
    db.commit()
    flash("Agora essa pessoa também administra a turma." if novo == "admin" else "Administração retirada.")
    return redirect(url_for("turmas.turma", gid=gid))


# ------------------------------------------------------------------ chat da turma
@bp.post("/bora-junto/<int:gid>/mensagem")
@requer_social
def mensagem(gid):
    _membro_ou_404(gid)
    texto = (request.form.get("texto") or "").strip()[:LIMITE_MENSAGEM]
    if texto:
        db = get_db()
        db.execute("INSERT INTO grupo_mensagens (grupo_id, autor, texto, alerta) VALUES (?, ?, ?, ?)",
                   (gid, g.uid, texto, seguranca.alerta_de(texto)))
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
    if uid == g.uid or uid == gr["criador"] or not (_sou_membro(gid) and _eh_admin(gr, g.uid)):
        abort(403)
    db = get_db()
    alvo = db.execute("SELECT papel FROM grupo_membros WHERE grupo_id = ? AND user_id = ?", (gid, uid)).fetchone()
    if alvo and alvo["papel"] == "admin" and gr["criador"] != g.uid:
        abort(403)  # só quem criou remove outro administrador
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
