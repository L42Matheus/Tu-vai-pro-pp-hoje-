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
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import IDADE_MINIMA_SOCIAL, esta_logado, idade, requer_social
from .cartas import MOTIVOS, MOTIVOS_DENUNCIA, bloqueados, hora_local, suspensos
from . import data, seguranca
from .contas_email import validar_formulario
from .feed import REACOES, preparar_foto
from .db import TURMA_DA_COMUNIDADE_SQL, get_db
from .passe import tem_passe

DESCRICAO_MAX = 100  # descrição curta da turma (cabe em 2 linhas no cartão)

bp = Blueprint("turmas", __name__)
LIMITE_MENSAGEM = 500
LIMITE_TITULO_TEMA = 50
MAX_TEMAS = 30
DIAS_PARA_ARQUIVAR_TEMA = 7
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


# Até onde a pessoa leu num tema (0 = Geral). Sem registro, vale a leitura antiga da turma.
LEU_ATE_SQL = """COALESCE((SELECT l.leu_ate FROM grupo_leituras l WHERE l.grupo_id = m.grupo_id
                     AND l.user_id = m.user_id AND l.tema = COALESCE(gm.tema_id, 0)), m.leu_ate)"""


def _leu_ate(gid: int, tema: int, associado) -> int:
    row = get_db().execute("SELECT leu_ate FROM grupo_leituras WHERE grupo_id = ? AND user_id = ? AND tema = ?",
                           (gid, g.uid, tema)).fetchone()
    return row["leu_ate"] if row else associado["leu_ate"]


def _tema_ou_404(gid: int, tema) -> int:
    """Valida o tema da turma; 0 (ou vazio) é o Geral."""
    if not tema:
        return 0
    row = get_db().execute("SELECT id FROM grupo_temas WHERE id = ? AND grupo_id = ?", (tema, gid)).fetchone()
    if row is None:
        abort(404)
    return row["id"]


def _temas(gid: int) -> list:
    """Blocos do chat: Geral + temas, com a última mensagem e quantas não lidas."""
    db = get_db()
    fora = _escondidos()
    filtro = f" AND gm.autor NOT IN ({','.join('?' * len(fora))})" if fora else ""
    temas = [{"id": 0, "titulo": "Geral", "criador": None, "criado_em": ""}] + [
        dict(r) for r in db.execute("SELECT id, titulo, criador, criado_em FROM grupo_temas WHERE grupo_id = ? ORDER BY id",
                                    (gid,))]
    ultimas = {r["tema"]: r for r in db.execute(
        f"""SELECT COALESCE(gm.tema_id, 0) AS tema, gm.id, gm.texto, gm.criado_em, gm.autor, u.nome
            FROM grupo_mensagens gm JOIN usuarios u ON u.id = gm.autor
            WHERE gm.id IN (SELECT MAX(gm.id) FROM grupo_mensagens gm WHERE gm.grupo_id = ?{filtro}
                            GROUP BY COALESCE(gm.tema_id, 0))""", (gid, *fora))}
    contagens = {r["tema"]: r for r in db.execute(
        f"""SELECT COALESCE(gm.tema_id, 0) AS tema, COUNT(*) AS total,
                   SUM(CASE WHEN gm.mencao = ? THEN 1 ELSE 0 END) AS mencoes
            FROM grupo_membros m JOIN grupo_mensagens gm ON gm.grupo_id = m.grupo_id AND gm.id > {LEU_ATE_SQL}
            WHERE m.grupo_id = ? AND m.user_id = ? AND gm.autor != ?{filtro}
            GROUP BY COALESCE(gm.tema_id, 0)""", (g.uid, gid, g.uid, g.uid, *fora))}
    for t in temas:
        u = ultimas.get(t["id"])
        t["ultima"] = {"nome": "Tu" if u["autor"] == g.uid else u["nome"], "texto": u["texto"][:90],
                       "hora": hora_local(u["criado_em"])} if u else None
        c = contagens.get(t["id"])
        t["nao_lidas"] = c["total"] if c else 0
        t["mencoes"] = c["mencoes"] if c else 0
        t["ordem"] = u["id"] if u else 0
        t["ativo_em"] = (u["criado_em"] if u else t["criado_em"]) or ""
    limite = (datetime.now(timezone.utc) - timedelta(days=DIAS_PARA_ARQUIVAR_TEMA)).strftime("%Y-%m-%d %H:%M:%S")
    geral, outros = temas[0], temas[1:]
    outros.sort(key=lambda t: t["ordem"] or t["id"], reverse=True)  # tema com conversa recente sobe
    for t in outros:
        # parado há 7 dias desce pros arquivados; mensagem nova (ou não lida) traz de volta
        t["arquivado"] = t["ativo_em"][:19] < limite and not t["nao_lidas"]
    return [geral] + outros


def mencoes_para_mim():
    if "mencoes_turma" not in g:
        g.mencoes_turma = {}
        rows = get_db().execute(
            f"""SELECT gm.grupo_id, gm.autor FROM grupo_membros m
               JOIN grupo_mensagens gm ON gm.grupo_id = m.grupo_id AND gm.id > {LEU_ATE_SQL}
               WHERE m.user_id = ? AND gm.mencao = ? AND gm.autor != ?""", (g.uid, g.uid, g.uid)).fetchall()
        if rows:
            fora = _escondidos()
            for r in rows:
                if r["autor"] not in fora:
                    gid = r["grupo_id"]
                    g.mencoes_turma[gid] = g.mencoes_turma.get(gid, 0) + 1
    return g.mencoes_turma


def _grupo(gid: int, *, incluir_exemplo=False):
    gr = get_db().execute(
        f"SELECT gr.*, {TURMA_DA_COMUNIDADE_SQL} AS da_comunidade FROM grupos gr WHERE gr.id = ?",
        (gid,),
    ).fetchone()
    if gr is None or (gr["privado"] and not _sou_membro(gid)):
        abort(404)
    if not incluir_exemplo and not gr["da_comunidade"] and esta_logado():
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
        """SELECT u.id, u.nome, u.foto, u.cidade, u.nascimento, m.papel, m.confirmou FROM grupo_membros m
           JOIN usuarios u ON u.id = m.user_id WHERE m.grupo_id = ? ORDER BY m.papel = 'admin' DESC, u.nome""",
        (gid,)).fetchall()
    fora = _escondidos()
    return [{**dict(r), "idade": idade(r["nascimento"])} for r in rows if r["id"] not in fora]


def _mensagens(gid: int, depois: int = 0, *, recentes=False, antes=None, mensagem_id=None, tema=None):
    db = get_db()
    fora = _escondidos()
    filtros = ["gm.grupo_id = ?", "gm.id > ?"]
    params = [gid, depois]
    if tema is not None:
        filtros.append("COALESCE(gm.tema_id, 0) = ?")
        params.append(tema)
    if antes is not None:
        filtros.append("gm.id < ?")
        params.append(antes)
    if mensagem_id is not None:
        filtros.append("gm.id = ?")
        params.append(mensagem_id)
    if fora:
        filtros.append(f"gm.autor NOT IN ({','.join('?' * len(fora))})")
        params.extend(fora)
    descendente = recentes or antes is not None
    ordem = "DESC" if descendente else "ASC"
    rows = db.execute(
        f"""SELECT gm.*, u.nome, r.autor AS resposta_autor, r.texto AS resposta_texto, ru.nome AS resposta_nome,
                   mu.nome AS mencao_nome
            FROM grupo_mensagens gm JOIN usuarios u ON u.id = gm.autor
            LEFT JOIN grupo_mensagens r ON r.id = gm.resposta_id AND r.grupo_id = gm.grupo_id
            LEFT JOIN usuarios ru ON ru.id = r.autor
            LEFT JOIN usuarios mu ON mu.id = gm.mencao
            WHERE {' AND '.join(filtros)} ORDER BY gm.id {ordem} LIMIT 60""", params).fetchall()
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    votos = db.execute(f"SELECT * FROM grupo_reacoes WHERE mensagem_id IN ({','.join('?' * len(ids))})", ids)
    reacoes = {mid: {chave: 0 for chave in REACOES} for mid in ids}
    minhas = {}
    for voto in votos:
        if voto["user_id"] not in fora:
            reacoes[voto["mensagem_id"]][voto["reacao"]] += 1
            if voto["user_id"] == g.uid:
                minhas[voto["mensagem_id"]] = voto["reacao"]
    resultado = []
    for r in reversed(rows) if descendente else rows:
        resposta = r["resposta_autor"] and r["resposta_autor"] not in fora
        resultado.append({
            "id": r["id"], "texto": r["texto"], "minha": r["autor"] == g.uid, "nome": r["nome"],
            "hora": hora_local(r["criado_em"]), "alerta": r["alerta"] if r["autor"] != g.uid else None,
            "resposta_id": r["resposta_id"] if resposta else None,
            "resposta_texto": r["resposta_texto"][:140] if resposta else None,
            "resposta_nome": r["resposta_nome"] if resposta else None,
            "mencao": r["mencao_nome"] if r["mencao"] not in fora else None,
            "me_mencionou": r["mencao"] == g.uid,
            "reacoes": reacoes[r["id"]], "minha_reacao": minhas.get(r["id"]),
            "tema": r["tema_id"] or 0,
        })
    return resultado


def _bloqueio_social():
    if not esta_logado():
        return "login"
    if not tem_passe():
        return "passe"
    if g.uid in suspensos():
        return "suspensao"
    anos = idade(g.usuario["nascimento"])
    if anos is None:
        return "nascimento"
    if anos < IDADE_MINIMA_SOCIAL:
        return "idade"
    return None


# ------------------------------------------------------------------ lista, entrar, criar
@bp.get("/bora-junto")
def lista():
    grupos = get_db().execute(
        f"""SELECT gr.*, COUNT(m.user_id) AS participantes, MAX(CASE WHEN m.user_id = ? THEN 1 ELSE 0 END) AS sou_membro,
                  (SELECT status FROM grupo_pedidos p WHERE p.grupo_id = gr.id AND p.user_id = ?
                   ORDER BY p.id DESC LIMIT 1) AS meu_pedido
           FROM grupos gr LEFT JOIN grupo_membros m ON m.grupo_id = gr.id
           WHERE (gr.privado = 0 OR EXISTS (
               SELECT 1 FROM grupo_membros gm WHERE gm.grupo_id = gr.id AND gm.user_id = ?
           )) AND (? = 0 OR {TURMA_DA_COMUNIDADE_SQL})
           GROUP BY gr.id ORDER BY sou_membro DESC, gr.patrocinado DESC, participantes DESC, gr.id DESC""",
        (g.uid, g.uid, g.uid, int(esta_logado()))).fetchall()
    return render_template("bora_junto.html", grupos=grupos)


@bp.get("/bora-junto/<int:gid>")
def turma(gid):
    gr = _grupo(gid, incluir_exemplo=True)
    if not gr["da_comunidade"] and esta_logado():
        return redirect(url_for("turmas.lista")), 302, {"Cache-Control": "private, no-store"}
    db = get_db()
    bloqueio = _bloqueio_social()
    social = bloqueio is None
    associado = db.execute("SELECT * FROM grupo_membros WHERE grupo_id = ? AND user_id = ?",
                            (gid, g.uid)).fetchone()
    membro = bool(associado and social)
    if gr["privado"] and not membro:
        abort(404)
    aba = request.args.get("aba", "hoje")
    if aba not in ("hoje", "chat", "mural", "memorias"):
        aba = "hoje"
    total = db.execute("SELECT COUNT(*) FROM grupo_membros WHERE grupo_id = ?", (gid,)).fetchone()[0]
    admin = membro and _eh_admin(gr, g.uid)
    meu = None if associado else _meu_pedido(gid)
    membros = _membros(gid) if membro and aba in ("hoje", "chat") else []
    mensagens = []
    nao_lidas = None
    anteriores = False
    temas = []
    tema = None
    tem_temas = False
    if membro and aba == "chat":
        tem_temas = db.execute("SELECT 1 FROM grupo_temas WHERE grupo_id = ? LIMIT 1", (gid,)).fetchone() is not None
        if "tema" in request.args or not tem_temas:  # sem temas, o Chat abre direto no Geral
            tid = _tema_ou_404(gid, request.args.get("tema", type=int))
            tema = {"id": 0, "titulo": "Geral"} if tid == 0 else dict(db.execute(
                "SELECT id, titulo, criador FROM grupo_temas WHERE id = ?", (tid,)).fetchone())
            antes = request.args.get("antes", type=int)
            mensagens = _mensagens(gid, recentes=True, antes=antes, tema=tid)
            leu = _leu_ate(gid, tid, associado)
            nao_lidas = next((m["id"] for m in mensagens if not m["minha"] and m["id"] > leu), None)
            anteriores = bool(mensagens and _mensagens(gid, antes=mensagens[0]["id"], tema=tid))
        else:
            temas = _temas(gid)
    return render_template(
        "turma.html", gr=gr, aba=aba, membro=membro, total=total, associado=associado,
        sou_criador=gr["criador"] == g.uid, sou_admin=admin, membros=membros, mensagens=mensagens,
        primeira_nao_lida=nao_lidas, anteriores=anteriores, opcoes_reacao=REACOES, temas=temas, tema=tema,
        max_temas=MAX_TEMAS, tem_temas=tem_temas,
        publicacoes=_publicacoes(gid, memorias=aba == "memorias") if membro and aba in ("mural", "memorias") else [],
        edicao=data.EDICAO, pedidos=_pedidos_pendentes(gr) if admin and aba == "hoje" else [],
        meu_pedido=meu, pode_pedir=_pode_pedir(meu), removido=_removido(gid),
        perguntas=perguntas_de(gr), social=social, bloqueio=bloqueio, motivos=MOTIVOS_DENUNCIA), 200, {
            "Cache-Control": "private, no-store"
        }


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
    acesso = f.get("acesso", "aprovacao")
    privado = int(acesso == "convite" or f.get("privado") == "sim")
    aprovacao = int(not privado and acesso == "aprovacao")
    perguntas = [q.strip()[:120] for q in f.getlist("pergunta") if q.strip()][:MAX_PERGUNTAS] if aprovacao else []
    db = get_db()
    cur = db.execute(
        """INSERT INTO grupos (nome, descricao, quando, onde, criador, criado_em, aprovacao, perguntas, privado, convite)
           VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?)""",
        (nome, " ".join((f.get("descricao") or "").split())[:DESCRICAO_MAX] or "Bora junto!",
         (f.get("quando") or "").strip()[:60] or None, (f.get("onde") or "").strip()[:80] or None, g.uid,
         aprovacao, json.dumps(perguntas, ensure_ascii=False), privado, secrets.token_urlsafe(24) if privado else None))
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
    resposta = request.form.get("resposta", type=int)
    mencao = request.form.get("mencao") or None
    tema = _tema_ou_404(gid, request.form.get("tema", type=int))
    if resposta or mencao or tema:
        validar_formulario()
    if resposta and not _mensagens(gid, mensagem_id=resposta, tema=tema):
        abort(404)
    if mencao and not any(p["id"] == mencao for p in _membros(gid)):
        abort(404)
    if texto:
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        _membro_ou_404(gid)
        db.execute("""INSERT INTO grupo_mensagens (grupo_id, autor, texto, alerta, resposta_id, mencao, tema_id)
                      VALUES (?, ?, ?, ?, ?, ?, ?)""",
                   (gid, g.uid, texto, seguranca.alerta_de(texto), resposta, mencao, tema or None))
        db.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(ok=True)
    return redirect(url_for("turmas.turma", gid=gid, aba="chat", tema=tema) + "#fim")


@bp.post("/bora-junto/<int:gid>/tema")
@requer_social
def criar_tema(gid):
    validar_formulario()
    titulo = " ".join((request.form.get("titulo") or "").split())[:LIMITE_TITULO_TEMA]
    if not titulo:
        flash("Dá um nome pro tema.")
        return redirect(url_for("turmas.turma", gid=gid, aba="chat"))
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    _membro_ou_404(gid)
    if db.execute("SELECT COUNT(*) FROM grupo_temas WHERE grupo_id = ?", (gid,)).fetchone()[0] >= MAX_TEMAS:
        db.commit()
        flash(f"A turma já tem {MAX_TEMAS} temas. Apaga um antigo pra abrir outro.")
        return redirect(url_for("turmas.turma", gid=gid, aba="chat"))
    existente = db.execute("SELECT id FROM grupo_temas WHERE grupo_id = ? AND LOWER(titulo) = LOWER(?)",
                           (gid, titulo)).fetchone()
    if existente:
        db.commit()
        return redirect(url_for("turmas.turma", gid=gid, aba="chat", tema=existente["id"]))
    tid = db.execute("INSERT INTO grupo_temas (grupo_id, titulo, criador) VALUES (?, ?, ?)",
                     (gid, titulo, g.uid)).lastrowid
    db.commit()
    return redirect(url_for("turmas.turma", gid=gid, aba="chat", tema=tid))


@bp.post("/bora-junto/<int:gid>/tema/<int:tid>/apagar")
@requer_social
def apagar_tema(gid, tid):
    validar_formulario()
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    gr = _membro_ou_404(gid)
    tema = db.execute("SELECT * FROM grupo_temas WHERE id = ? AND grupo_id = ?", (tid, gid)).fetchone()
    if tema is None:
        abort(404)
    if not (_eh_admin(gr, g.uid) or tema["criador"] == g.uid):
        abort(403)
    db.execute("DELETE FROM grupo_mensagens WHERE tema_id = ?", (tid,))
    db.execute("DELETE FROM grupo_leituras WHERE grupo_id = ? AND tema = ?", (gid, tid))
    db.execute("DELETE FROM grupo_temas WHERE id = ?", (tid,))
    db.commit()
    flash(f"Tema “{tema['titulo']}” apagado.")
    return redirect(url_for("turmas.turma", gid=gid, aba="chat"))


@bp.get("/bora-junto/<int:gid>/novas")
@requer_social
def novas(gid):
    gr = _membro_ou_404(gid)
    tema = _tema_ou_404(gid, request.args.get("tema", type=int))
    mensagens = _mensagens(gid, request.args.get("depois", default=0, type=int), tema=tema)
    if request.args.get("html") == "sim":
        cards = render_template("_turma_mensagens.html", mensagens=mensagens, gr=gr,
                                motivos=MOTIVOS_DENUNCIA, opcoes_reacao=REACOES)
        return jsonify(html=cards), 200, {"Cache-Control": "private, no-store"}
    return jsonify(mensagens=mensagens), 200, {"Cache-Control": "private, no-store"}


@bp.post("/bora-junto/<int:gid>/lidas")
@requer_social
def lidas(gid):
    _membro_ou_404(gid)
    validar_formulario()
    ate = request.form.get("ate", type=int)
    tema = _tema_ou_404(gid, request.form.get("tema", type=int))
    db = get_db()
    if ate and db.execute("SELECT 1 FROM grupo_mensagens WHERE grupo_id = ? AND id = ? AND COALESCE(tema_id, 0) = ?",
                          (gid, ate, tema)).fetchone():
        base = db.execute("SELECT leu_ate FROM grupo_membros WHERE grupo_id = ? AND user_id = ?",
                          (gid, g.uid)).fetchone()["leu_ate"]
        db.execute("""INSERT INTO grupo_leituras (grupo_id, user_id, tema, leu_ate) VALUES (?, ?, ?, ?)
                      ON CONFLICT(grupo_id, user_id, tema) DO UPDATE SET leu_ate = CASE
                          WHEN grupo_leituras.leu_ate > excluded.leu_ate THEN grupo_leituras.leu_ate
                          ELSE excluded.leu_ate END""", (gid, g.uid, tema, max(ate, base)))
        db.commit()
    return "", 204


@bp.post("/bora-junto/<int:gid>/mensagem/<int:mid>/reagir")
@requer_social
def reagir(gid, mid):
    validar_formulario()
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    gr = _membro_ou_404(gid)
    if not _mensagens(gid, mensagem_id=mid):
        abort(404)
    reacao = request.form.get("reacao")
    if reacao not in REACOES:
        abort(400)
    if not db.execute("DELETE FROM grupo_reacoes WHERE mensagem_id = ? AND user_id = ? AND reacao = ?",
                      (mid, g.uid, reacao)).rowcount:
        db.execute("""INSERT INTO grupo_reacoes (mensagem_id, user_id, reacao) VALUES (?, ?, ?)
                      ON CONFLICT(mensagem_id, user_id) DO UPDATE SET reacao = excluded.reacao""",
                   (mid, g.uid, reacao))
    db.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(html=render_template("_turma_mensagens.html", mensagens=_mensagens(gid, mensagem_id=mid),
                                             gr=gr, motivos=MOTIVOS_DENUNCIA, opcoes_reacao=REACOES))
    tema = _mensagens(gid, mensagem_id=mid)[0]["tema"]
    return redirect(url_for("turmas.turma", gid=gid, aba="chat", tema=tema) + f"#msg-{mid}")


# ------------------------------------------------------------------ espaço da turma
@bp.post("/bora-junto/<int:gid>/encontro")
@requer_social
def editar_encontro(gid):
    gr = _membro_ou_404(gid)
    validar_formulario()
    if not _eh_admin(gr, g.uid):
        abort(403)
    quando = request.form.get("quando", "").strip()[:60]
    onde = request.form.get("onde", "").strip()[:80]
    recado = request.form.get("recado", "").strip()[:300]
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    atual = _membro_ou_404(gid)
    if not _eh_admin(atual, g.uid):
        abort(403)
    if (quando, onde) != (atual["quando"] or "", atual["onde"] or ""):
        db.execute("UPDATE grupo_membros SET confirmou = 0 WHERE grupo_id = ?", (gid,))
    db.execute("UPDATE grupos SET quando = ?, onde = ?, recado = ? WHERE id = ?", (quando, onde, recado, gid))
    db.commit()
    flash("Encontro e recado atualizados.")
    return redirect(url_for("turmas.turma", gid=gid))


@bp.post("/bora-junto/<int:gid>/confirmar")
@requer_social
def confirmar_encontro(gid):
    validar_formulario()
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    gr = _membro_ou_404(gid)
    if not gr["quando"] and not gr["onde"]:
        abort(404)
    if request.form.get("quando", "") != (gr["quando"] or "") or request.form.get("onde", "") != (gr["onde"] or ""):
        db.rollback()
        flash("O encontro mudou. Confere o novo horário antes de confirmar.")
        return redirect(url_for("turmas.turma", gid=gid) + "#encontro")
    confirmar = request.form.get("confirmar")
    if confirmar not in ("sim", "nao"):
        abort(400)
    db.execute("UPDATE grupo_membros SET confirmou = ? WHERE grupo_id = ? AND user_id = ?",
               (int(confirmar == "sim"), gid, g.uid))
    db.commit()
    return redirect(url_for("turmas.turma", gid=gid) + "#encontro")


@bp.post("/bora-junto/<int:gid>/privacidade")
@requer_social
def privacidade(gid):
    gr = _membro_ou_404(gid)
    validar_formulario()
    if gr["criador"] != g.uid:
        abort(403)
    acao = request.form.get("acao")
    if acao not in ("privado", "novo"):
        abort(400)
    if acao == "novo" and not gr["privado"]:
        abort(400)
    db = get_db()
    db.execute("UPDATE grupos SET privado = 1, convite = ? WHERE id = ?", (secrets.token_urlsafe(24), gid))
    db.commit()
    flash("O novo link de convite já pode ser compartilhado.")
    return redirect(url_for("turmas.turma", gid=gid) + "#convites")


@bp.route("/bora-junto/<int:gid>/convite/<token>", methods=["GET", "POST"])
def convite(gid, token):
    db = get_db()
    if request.method == "POST":
        validar_formulario()
        db.execute("BEGIN IMMEDIATE")
    gr = db.execute("SELECT * FROM grupos WHERE id = ? AND privado = 1", (gid,)).fetchone()
    if not gr or not secrets.compare_digest((gr["convite"] or "").encode(), token.encode()) or _removido(gid):
        abort(404)
    social = _bloqueio_social() is None
    if social and _sou_membro(gid):
        return redirect(url_for("turmas.turma", gid=gid))
    if request.method == "POST":
        if not social:
            abort(403)
        db.execute("INSERT OR IGNORE INTO grupo_membros (user_id, grupo_id) VALUES (?, ?)", (g.uid, gid))
        db.commit()
        return redirect(url_for("turmas.turma", gid=gid))
    return render_template("turma_convite.html", gr=gr, social=social), 200, {
        "Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store"
    }


def _publicacoes(gid, *, memorias=False):
    db = get_db()
    campo_memoria = "AND p.memoria_em IS NOT NULL" if memorias else ""
    ordem = "p.edicao DESC, p.capa DESC, p.memoria_em DESC, p.id DESC" if memorias else "p.id DESC"
    rows = db.execute(
        f"""SELECT p.id, p.autor, p.tipo, p.texto, p.opcoes, p.edicao, p.criado_em, p.memoria_em, p.capa, (p.foto IS NOT NULL OR p.foto_chave IS NOT NULL) AS tem_foto,
                   u.nome, (SELECT opcao FROM grupo_votos v WHERE v.publicacao_id = p.id AND v.user_id = ?) AS meu_voto
            FROM grupo_publicacoes p JOIN usuarios u ON u.id = p.autor
            WHERE p.grupo_id = ? {campo_memoria} ORDER BY {ordem}""", (g.uid, gid)).fetchall()
    fora = _escondidos()
    contagens = {}
    for voto in db.execute("""SELECT v.publicacao_id, v.opcao, COUNT(*) AS total FROM grupo_votos v
                               JOIN grupo_publicacoes p ON p.id = v.publicacao_id WHERE p.grupo_id = ?
                               GROUP BY v.publicacao_id, v.opcao""", (gid,)):
        contagens[(voto["publicacao_id"], voto["opcao"])] = voto["total"]
    return [{**dict(p), "opcoes": [{"texto": texto, "votos": contagens.get((p["id"], i), 0)}
                                  for i, texto in enumerate(json.loads(p["opcoes"]))]}
            for p in rows if p["autor"] not in fora]


def _publicacao(gid, pid):
    p = get_db().execute("""SELECT id, autor, tipo, texto, opcoes, edicao, memoria_em, capa
                            FROM grupo_publicacoes WHERE grupo_id = ? AND id = ?""", (gid, pid)).fetchone()
    if not p or p["autor"] in _escondidos():
        abort(404)
    return p


@bp.post("/bora-junto/<int:gid>/mural")
@requer_social
def publicar(gid):
    gr = _membro_ou_404(gid)
    validar_formulario()
    tipo = request.form.get("tipo", "post")
    if tipo not in ("post", "aviso", "enquete"):
        abort(400)
    if tipo == "aviso" and not _eh_admin(gr, g.uid):
        abort(403)
    destino = url_for("turmas.turma", gid=gid, aba="mural")
    texto = request.form.get("texto", "").strip()[:400]
    arquivo = request.files.get("foto")
    foto = preparar_foto(arquivo) if arquivo and tipo != "enquete" else None
    opcoes = []
    if arquivo and not foto:
        flash("Escolhe uma foto JPG, PNG ou WebP de até 3 MB para publicar.")
        return redirect(destino)
    if tipo == "enquete":
        opcoes = [op.strip()[:80] for op in request.form.get("opcoes", "").splitlines() if op.strip()]
        if not 2 <= len(opcoes) <= 5 or len({op.casefold() for op in opcoes}) != len(opcoes):
            flash("Coloca de 2 a 5 opções diferentes, uma por linha.")
            return redirect(destino)
    if not texto and not foto:
        flash("Escreve algo ou escolhe uma foto.")
        return redirect(destino)
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    gr = _membro_ou_404(gid)
    if tipo == "aviso" and not _eh_admin(gr, g.uid):
        abort(403)
    pub = db.execute("INSERT INTO grupo_publicacoes (grupo_id, autor, tipo, texto, opcoes, foto, edicao) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (gid, g.uid, tipo, texto, json.dumps(opcoes, ensure_ascii=False), foto, data.EDICAO))
    db.commit()
    if foto:
        _mover_foto_pro_bucket(pub.lastrowid, foto)
    return redirect(destino)


def _mover_foto_pro_bucket(pid: int, foto: bytes) -> str | None:
    from . import armazenamento
    chave = f"mural/{pid}/foto.jpg"
    if not armazenamento.guardar({chave: (foto, "image/jpeg")}):
        return None
    db = get_db()
    db.execute("UPDATE grupo_publicacoes SET foto = NULL, foto_chave = ? WHERE id = ?", (chave, pid))
    db.commit()
    return chave


@bp.get("/bora-junto/<int:gid>/mural/<int:pid>/foto")
@requer_social
def foto_mural(gid, pid):
    _membro_ou_404(gid)
    _publicacao(gid, pid)
    from . import armazenamento
    from .imagens import resposta_foto
    foto = get_db().execute("SELECT foto, foto_chave FROM grupo_publicacoes WHERE id = ?", (pid,)).fetchone()
    if not foto or not (foto["foto"] or foto["foto_chave"]):
        abort(404)
    chave = foto["foto_chave"] or _mover_foto_pro_bucket(pid, bytes(foto["foto"]))  # antiga vai pro bucket
    if chave is None:
        return resposta_foto(bytes(foto["foto"]), "image/jpeg")
    return redirect(armazenamento.link(chave), code=302)


@bp.post("/bora-junto/<int:gid>/mural/<int:pid>/<acao>")
@requer_social
def acao_mural(gid, pid, acao):
    gr = _membro_ou_404(gid)
    validar_formulario()
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    gr = _membro_ou_404(gid)
    p = _publicacao(gid, pid)
    admin = _eh_admin(gr, g.uid)
    aba = "mural"
    if acao == "votar":
        opcao = request.form.get("opcao", type=int)
        if p["tipo"] != "enquete" or opcao is None or not 0 <= opcao < len(json.loads(p["opcoes"])):
            abort(400)
        db.execute("""INSERT INTO grupo_votos (publicacao_id, user_id, opcao) VALUES (?, ?, ?)
                      ON CONFLICT(publicacao_id, user_id) DO UPDATE SET opcao = excluded.opcao""", (pid, g.uid, opcao))
    elif acao in ("guardar", "retirar"):
        if p["autor"] != g.uid or p["tipo"] == "enquete":
            abort(403)
        if acao == "guardar":
            db.execute("UPDATE grupo_publicacoes SET memoria_em = COALESCE(memoria_em, CURRENT_TIMESTAMP) WHERE id = ?", (pid,))
            flash("Publicação guardada nas Memórias.")
        else:
            db.execute("UPDATE grupo_publicacoes SET memoria_em = NULL, capa = 0 WHERE id = ?", (pid,))
            aba = "memorias"
    elif acao == "capa":
        if not admin or not p["memoria_em"]:
            abort(403)
        db.execute("UPDATE grupo_publicacoes SET capa = CASE WHEN id = ? THEN 1 ELSE 0 END WHERE grupo_id = ? AND edicao = ?", (pid, gid, p["edicao"]))
        aba = "memorias"
    elif acao == "apagar":
        if not (admin or p["autor"] == g.uid):
            abort(403)
        foto_bucket = db.execute("SELECT foto_chave FROM grupo_publicacoes WHERE id = ?", (pid,)).fetchone()["foto_chave"]
        db.execute("DELETE FROM grupo_publicacoes WHERE id = ?", (pid,))
    elif acao == "denunciar":
        motivo = request.form.get("motivo")
        if p["autor"] == g.uid or motivo not in MOTIVOS:
            abort(400)
        db.execute("INSERT INTO denuncias (denunciante, denunciado, motivo, detalhe) VALUES (?, ?, ?, ?)",
                   (g.uid, p["autor"], motivo, f"Mural da turma '{gr['nome']}': {p['texto'][:400]}"))
        db.execute("INSERT OR IGNORE INTO bloqueios (user_id, bloqueado_id) VALUES (?, ?)", (g.uid, p["autor"]))
        flash("Denúncia enviada. Tu não vê mais as publicações dessa pessoa.")
    else:
        abort(404)
    db.commit()
    if acao == "apagar":
        from . import armazenamento
        armazenamento.apagar([foto_bucket])  # depois do banco confirmar
    return redirect(url_for("turmas.turma", gid=gid, aba=aba))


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
    return redirect(url_for("turmas.turma", gid=m["grupo_id"], aba="chat"))
