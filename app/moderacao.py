"""Painel de moderação: denúncias, contas em revisão, Resenha oculta, banidos e histórico.

Quem pode entrar:
- Conta logada com Google cujo e-mail está em MODERADORES (variável no Railway); ou
- Conta logada que digitou a MODERACAO_CHAVE (variável no Railway) em /moderacao/entrar.
  Serve enquanto o login com Google não está ligado (o login de demonstração não confirma e-mail).
Para quem não é moderador, as páginas respondem 404 (nem parecem existir).
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request, session,
                   url_for)

from . import data, enquetes
from .auth import _apagar_arquivo_foto, esta_logado, idade
from .cartas import MOTIVOS, suspensos
from .db import get_db

bp = Blueprint("moderacao", __name__, url_prefix="/moderacao")


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def eh_moderador() -> bool:
    if "uid" not in g or not esta_logado():
        return False
    if session.get("moderador") == g.uid:
        return True
    emails = {e.strip().lower() for e in (current_app.config.get("MODERADORES") or "").split(",") if e.strip()}
    if not emails:
        return False
    row = get_db().execute("SELECT 1 FROM identidades WHERE user_id = ? AND provedor = 'google' AND lower(email) IN ({})"
                           .format(",".join("?" * len(emails))), (g.uid, *emails)).fetchone()
    return row is not None


def requer_moderador(view):
    @wraps(view)
    def envolvida(*args, **kwargs):
        if not eh_moderador():
            abort(404)
        return view(*args, **kwargs)
    return envolvida


def registrar(acao: str, alvo: str = None, detalhe: str = None):
    get_db().execute("INSERT INTO moderacao_log (moderador, acao, alvo, detalhe) VALUES (?, ?, ?, ?)",
                     (g.uid, acao, alvo, (detalhe or "")[:500] or None))


@bp.app_template_filter("data_cg")
def data_cg(utc_texto) -> str:
    """'2026-11-28 02:01:00' (UTC) -> '27/11 23:01' em Campina Grande."""
    from datetime import timedelta
    try:
        dt = datetime.strptime(str(utc_texto)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return str(utc_texto or "")
    return dt.astimezone(timezone(timedelta(hours=-3))).strftime("%d/%m %H:%M")


@bp.app_context_processor
def contexto_moderacao():
    return {"eh_moderador": eh_moderador()}


# ------------------------------------------------------------------ entrar com a chave
@bp.route("/entrar", methods=["GET", "POST"])
def entrar():
    chave = current_app.config.get("MODERACAO_CHAVE") or ""
    if not chave or not esta_logado():
        abort(404)
    if request.method == "POST":
        if secrets.compare_digest((request.form.get("chave") or "").encode(), chave.encode()):
            session["moderador"] = g.uid
            registrar("entrou com a chave")
            get_db().commit()
            return redirect(url_for("moderacao.painel"))
        flash("Chave errada.")
    return render_template("moderacao/entrar.html")


@bp.post("/sair")
@requer_moderador
def sair():
    session.pop("moderador", None)
    return redirect(url_for("main.inicio"))


@bp.get("/contatos")
@requer_moderador
def contatos():
    antes = request.args.get("antes", type=int)
    if antes is not None and not 1 <= antes <= 2**63 - 1:
        abort(404)
    db = get_db()
    if antes is None:
        mensagens = db.execute("SELECT * FROM contatos ORDER BY id DESC LIMIT 51").fetchall()
    else:
        mensagens = db.execute("SELECT * FROM contatos WHERE id < ? ORDER BY id DESC LIMIT 51", (antes,)).fetchall()
    return render_template("moderacao/contatos.html", assuntos=data.ASSUNTOS_CONTATO, contatos=mensagens[:50],
                           anteriores=mensagens[49]["id"] if len(mensagens) > 50 else None,
                           paginando=antes is not None)


# ------------------------------------------------------------------ painel
def _contas_em_revisao() -> list:
    db = get_db()
    ids = suspensos() - {r["id"] for r in db.execute("SELECT id FROM usuarios WHERE banido_em IS NOT NULL")}
    abertas = {r["denunciado"] for r in db.execute("SELECT DISTINCT denunciado FROM denuncias WHERE resolvida_em IS NULL")}
    contas = []
    for uid in sorted(ids | abertas):
        u = db.execute("SELECT * FROM usuarios WHERE id = ?", (uid,)).fetchone()
        if u is None:
            continue
        dens = db.execute(
            """SELECT d.*, r.nome AS denunciante_nome FROM denuncias d LEFT JOIN usuarios r ON r.id = d.denunciante
               WHERE d.denunciado = ? AND d.resolvida_em IS NULL ORDER BY d.id DESC""", (uid,)).fetchall()
        provas = []
        for d in dens:
            if d["carta_id"]:
                carta = db.execute("SELECT * FROM cartas WHERE id = ?", (d["carta_id"],)).fetchone()
                msgs = db.execute(
                    """SELECT m.texto, m.criado_em, u.nome FROM mensagens m JOIN usuarios u ON u.id = m.autor
                       WHERE m.carta_id = ? ORDER BY m.id DESC LIMIT 15""", (d["carta_id"],)).fetchall()
                provas.append({"denuncia": d["id"], "correio": carta["mensagem"] if carta else None,
                               "mensagens": list(reversed(msgs))})
        contas.append({"u": u, "idade": idade(u["nascimento"]), "suspensa": uid in ids, "denuncias": dens,
                       "provas": provas, "motivos": sorted({MOTIVOS.get(d["motivo"], d["motivo"]) for d in dens})})
    contas.sort(key=lambda c: (not c["suspensa"], -len(c["denuncias"])))
    return contas


@bp.get("")
@requer_moderador
def painel():
    db = get_db()
    posts = db.execute(
        """SELECT p.*, u.nome, (SELECT COUNT(*) FROM conteudo_denuncias d WHERE d.alvo_tipo = 'post' AND d.alvo_id = p.id
                                AND d.resolvida_em IS NULL) AS denuncias
           FROM posts p JOIN usuarios u ON u.id = p.autor WHERE p.oculto = 1 ORDER BY p.id DESC LIMIT 50""").fetchall()
    comentarios = db.execute(
        """SELECT c.*, u.nome FROM post_comentarios c JOIN usuarios u ON u.id = c.autor
           WHERE c.oculto = 1 ORDER BY c.id DESC LIMIT 50""").fetchall()
    banidos = db.execute(
        """SELECT b.*, u.nome FROM banidos b LEFT JOIN usuarios u ON u.id = b.user_id ORDER BY b.criado_em DESC""").fetchall()
    log = db.execute(
        """SELECT l.*, u.nome AS moderador_nome FROM moderacao_log l LEFT JOIN usuarios u ON u.id = l.moderador
           ORDER BY l.id DESC LIMIT 30""").fetchall()
    contas = _contas_em_revisao()
    from .market import lojas_pendentes
    from .city import para_moderacao
    from .lojista import para_moderacao as barracas_lojistas
    from .verificacao import MOTIVOS_RECUSA, pendentes as verificacoes_pendentes
    return render_template("moderacao/painel.html", verificacoes=verificacoes_pendentes(),
                           motivos_verificacao=MOTIVOS_RECUSA, contas=contas, posts=posts, comentarios=comentarios,
                           banidos=banidos, log=log, lojas=lojas_pendentes(), barracas=para_moderacao(),
                           barracas_loja=barracas_lojistas(),
                           resumo={"revisao": sum(1 for c in contas if c["suspensa"]),
                                   "abertas": sum(len(c["denuncias"]) for c in contas),
                                   "ocultos": len(posts) + len(comentarios), "banidos": len(banidos)})


@bp.route("/enquetes", methods=["GET", "POST"])
@bp.route("/enquetes/<int:eid>", methods=["GET", "POST"])
@requer_moderador
def enquetes_inicio(eid=None):
    db = get_db()
    csrf = session.get("csrf_enquetes")
    if request.method == "POST":
        if not csrf or not secrets.compare_digest(csrf.encode(), request.form.get("csrf", "").encode()):
            abort(400)
        db.execute("BEGIN IMMEDIATE")

    registro = None
    if eid is not None:
        registro = db.execute("SELECT * FROM enquetes_inicio WHERE id = ?", (eid,)).fetchone()
        if registro is None:
            abort(404)
    votos = db.execute("SELECT COUNT(*) FROM votos WHERE enquete_id = ?",
                       (enquetes.chave(registro),)).fetchone()[0] if registro else 0

    if request.method == "POST":
        if registro and request.form.get("versao", type=int) != registro["versao"]:
            db.rollback()
            flash("A enquete foi editada em outra aba. Confere a versão atual.")
            return redirect(url_for("moderacao.enquetes_inicio", eid=eid))

        atracao = request.form.get("atracao", "").strip()
        pergunta = request.form.get("pergunta", "").strip()
        detalhes = request.form.get("detalhes", "").strip()
        tipo = request.form.get("tipo", "")
        alternativas = [linha.strip() for linha in request.form.get("opcoes", "").splitlines() if linha.strip()]
        if tipo == "presenca":
            alternativas = list(enquetes.OPCOES_PRESENCA)
        try:
            inicio = enquetes.horario_utc(request.form.get("inicio", ""))
            fim = enquetes.horario_utc(request.form.get("fim", ""))
        except (ValueError, OverflowError):
            inicio = fim = ""

        if not (1 <= len(atracao) <= 70 and 1 <= len(pergunta) <= 120 and len(detalhes) <= 100
                and tipo in ("presenca", "opiniao")):
            flash("Confere o nome da atração, a pergunta e o tipo da enquete.")
        elif not inicio or fim <= inicio:
            flash("Escolhe um horário de encerramento depois do início.")
        elif not (2 <= len(alternativas) <= 5 and all(len(op) <= 80 for op in alternativas)
                  and len({op.casefold() for op in alternativas}) == len(alternativas)):
            flash("Coloca de 2 a 5 opções diferentes, com até 80 caracteres cada.")
        elif votos and (atracao != registro["atracao"] or pergunta != registro["pergunta"]
                        or tipo != registro["tipo"] or alternativas != list(enquetes.opcoes(registro))):
            flash("Uma enquete com votos precisa manter a atração, a pergunta, o tipo e as opções. Cria uma nova para mudar esses campos.")
        else:
            campos = (atracao, pergunta, detalhes, tipo, json.dumps(alternativas, ensure_ascii=False),
                      inicio, fim, int(request.form.get("publicada") == "sim"))
            if registro:
                db.execute("""UPDATE enquetes_inicio SET atracao = ?, pergunta = ?, detalhes = ?, tipo = ?, opcoes = ?,
                              inicio = ?, fim = ?, publicada = ?, versao = versao + 1 WHERE id = ?""", (*campos, eid))
            else:
                eid = db.execute("""INSERT INTO enquetes_inicio (atracao, pergunta, detalhes, tipo, opcoes, inicio, fim, publicada)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", campos).lastrowid
            registrar("editou enquete" if registro else "criou enquete", str(eid), atracao)
            db.commit()
            flash("Enquete salva.")
            return redirect(url_for("moderacao.enquetes_inicio"))
        db.rollback()
        campos_form = request.form
    elif registro:
        campos_form = dict(registro)
        campos_form.update(inicio=enquetes.horario_local(registro["inicio"]), fim=enquetes.horario_local(registro["fim"]),
                           opcoes="\n".join(enquetes.opcoes(registro)), publicada="sim" if registro["publicada"] else "")
    else:
        campos_form = {"tipo": "presenca", "publicada": "sim"}

    if not csrf:
        csrf = session["csrf_enquetes"] = secrets.token_urlsafe(24)
    lista = db.execute("SELECT * FROM enquetes_inicio ORDER BY inicio DESC, id DESC").fetchall()
    ativa = enquetes.ativa()
    return render_template("moderacao/enquetes.html", lista=lista, ativa=ativa, agora=enquetes.agora(),
                           formulario=campos_form, registro=registro, votos=votos, csrf=csrf)


# ------------------------------------------------------------------ ações sobre contas
def _conta(uid: str):
    u = get_db().execute("SELECT * FROM usuarios WHERE id = ?", (uid,)).fetchone()
    if u is None:
        abort(404)
    return u


@bp.post("/conta/<uid>/reativar")
@requer_moderador
def reativar(uid):
    _conta(uid)
    db = get_db()
    db.execute("UPDATE denuncias SET resolvida_em = ?, resultado = 'arquivada', resolvida_por = ? "
               "WHERE denunciado = ? AND resolvida_em IS NULL", (_agora(), g.uid, uid))
    registrar("reativou conta (denúncias arquivadas)", uid)
    db.commit()
    flash("Denúncias arquivadas. A conta voltou ao normal.")
    return redirect(url_for("moderacao.painel"))


@bp.post("/conta/<uid>/banir")
@requer_moderador
def banir(uid):
    u = _conta(uid)
    if uid == g.uid:
        abort(400)
    motivo = (request.form.get("motivo") or "").strip()[:200] or "Violação das regras da comunidade"
    db = get_db()
    db.execute("UPDATE usuarios SET banido_em = ?, banido_motivo = ?, meu_par_ativo = 0 WHERE id = ?",
               (_agora(), motivo, uid))
    db.execute("UPDATE denuncias SET resolvida_em = ?, resultado = 'confirmada', resolvida_por = ? "
               "WHERE denunciado = ? AND resolvida_em IS NULL", (_agora(), g.uid, uid))
    emails = {r["email"].lower() for r in db.execute("SELECT email FROM identidades WHERE user_id = ? AND email IS NOT NULL", (uid,))}
    if u["email"]:
        emails.add(u["email"].lower())
    for e in emails:
        db.execute("INSERT OR IGNORE INTO banidos (email, user_id, motivo) VALUES (?, ?, ?)", (e, uid, motivo))
    db.execute("DELETE FROM grupo_membros WHERE user_id = ?", (uid,))
    db.execute("UPDATE posts SET oculto = 1 WHERE autor = ?", (uid,))
    registrar("baniu conta", uid, motivo)
    db.commit()
    flash(f"{u['nome']} foi banido(a).")
    return redirect(url_for("moderacao.painel"))


@bp.post("/conta/<uid>/desbanir")
@requer_moderador
def desbanir(uid):
    _conta(uid)
    db = get_db()
    db.execute("UPDATE usuarios SET banido_em = NULL, banido_motivo = NULL WHERE id = ?", (uid,))
    db.execute("DELETE FROM banidos WHERE user_id = ?", (uid,))
    registrar("desbaniu conta", uid)
    db.commit()
    flash("Banimento desfeito.")
    return redirect(url_for("moderacao.painel") + "#banidos")


@bp.post("/conta/<uid>/remover-foto")
@requer_moderador
def remover_foto(uid):
    u = _conta(uid)
    _apagar_arquivo_foto(u["foto"])
    db = get_db()
    db.execute("UPDATE usuarios SET foto = NULL WHERE id = ?", (uid,))
    registrar("removeu foto de perfil", uid)
    db.commit()
    flash("Foto removida.")
    return redirect(url_for("moderacao.painel"))


# ------------------------------------------------------------------ Resenha
@bp.post("/<alvo>/<int:aid>/<acao>")
@requer_moderador
def conteudo(alvo, aid, acao):
    if alvo not in ("post", "comentario") or acao not in ("restaurar", "apagar"):
        abort(404)
    tabela = "posts" if alvo == "post" else "post_comentarios"
    db = get_db()
    item = db.execute(f"SELECT * FROM {tabela} WHERE id = ?", (aid,)).fetchone()
    if item is None:
        abort(404)
    if acao == "restaurar":
        db.execute(f"UPDATE {tabela} SET oculto = 0 WHERE id = ?", (aid,))
        db.execute("UPDATE conteudo_denuncias SET resolvida_em = ? WHERE alvo_tipo = ? AND alvo_id = ?", (_agora(), alvo, aid))
        # as denúncias contra o autor por causa deste conteúdo também são arquivadas
        db.execute("""UPDATE denuncias SET resolvida_em = ?, resultado = 'arquivada', resolvida_por = ?
                      WHERE denunciado = ? AND resolvida_em IS NULL AND detalhe = ?""",
                   (_agora(), g.uid, item["autor"], f"Resenha ({alvo}): {item['texto'][:400]}"))
    else:
        db.execute(f"DELETE FROM {tabela} WHERE id = ?", (aid,))
    registrar(f"{acao} {alvo}", str(aid))
    db.commit()
    flash("Restaurado." if acao == "restaurar" else "Apagado.")
    return redirect(url_for("moderacao.painel") + "#resenha")


# ------------------------------------------------------------------ Meu par: verificação por selfie
@bp.get("/verificacao/<int:vid>/selfie")
@requer_moderador
def selfie_verificacao(vid):
    from flask import Response
    from .verificacao import selfie
    return Response(selfie(vid), mimetype="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@bp.post("/verificacao/<int:vid>/<acao>")
@requer_moderador
def decidir_verificacao(vid, acao):
    from .contas_email import validar_formulario
    from .verificacao import MOTIVOS_RECUSA, decidir
    validar_formulario()
    if acao not in ("aprovar", "recusar"):
        abort(404)
    motivo = MOTIVOS_RECUSA.get(request.form.get("motivo"), MOTIVOS_RECUSA["foto"])
    uid = decidir(vid, acao == "aprovar", motivo, g.uid)
    if uid is None:
        flash("Essa selfie já foi analisada.")
        return redirect(url_for("moderacao.painel") + "#verificacoes")
    registrar(f"{acao} verificação", uid, None if acao == "aprovar" else motivo)
    get_db().commit()
    flash("Perfil verificado." if acao == "aprovar" else "Selfie recusada. A pessoa vê o motivo e pode tentar de novo.")
    return redirect(url_for("moderacao.painel") + "#verificacoes")


# ------------------------------------------------------------------ PP Market
@bp.post("/loja/<int:lid>/<acao>")
@requer_moderador
def loja(lid, acao):
    from .contas_email import validar_formulario
    validar_formulario()
    if acao not in ("aprovar", "recusar"):
        abort(404)
    db = get_db()
    item = db.execute("SELECT nome FROM lojas WHERE id = ?", (lid,)).fetchone()
    if item is None:
        abort(404)
    motivo = (request.form.get("motivo") or "").strip()[:200] or None
    db.execute("UPDATE lojas SET status = ?, motivo = ?, decidido_em = ?, decidido_por = ? WHERE id = ?",
               ("aprovada" if acao == "aprovar" else "recusada", motivo if acao == "recusar" else None,
                _agora(), g.uid, lid))
    registrar(f"{acao} loja", str(lid), item["nome"])
    db.commit()
    flash("Loja aprovada e no ar." if acao == "aprovar" else "Loja recusada.")
    return redirect(url_for("moderacao.painel") + "#market")


# ------------------------------------------------------------------ PP City: barracas da galera
@bp.post("/barraca/<int:pid>/<acao>")
@requer_moderador
def barraca(pid, acao):
    from .contas_email import validar_formulario
    validar_formulario()
    if acao not in ("confirmar", "restaurar", "apagar"):
        abort(404)
    db = get_db()
    item = db.execute("SELECT nome FROM city_pontos WHERE id = ? AND origem = 'galera'", (pid,)).fetchone()
    if item is None:
        abort(404)
    if acao == "apagar":
        db.execute("DELETE FROM city_pontos WHERE id = ?", (pid,))
    else:
        db.execute("UPDATE city_pontos SET oculto = 0, revisado = 1 WHERE id = ?", (pid,))
        if acao == "restaurar":
            db.execute("DELETE FROM city_denuncias WHERE ponto_id = ?", (pid,))
    registrar(f"{acao} marcação do mapa", str(pid), item["nome"])
    db.commit()
    flash({"confirmar": "Marcação confirmada.", "restaurar": "Marcação de volta no mapa.", "apagar": "Marcação apagada."}[acao])
    return redirect(url_for("moderacao.painel") + "#pp-city")


# ------------------------------------------------------------------ Área da loja: barracas pagas
@bp.post("/barraca-loja/<int:bid>/<acao>")
@requer_moderador
def barraca_loja(bid, acao):
    from .contas_email import validar_formulario
    validar_formulario()
    if acao not in ("aprovar", "recusar", "conferida"):
        abort(404)
    db = get_db()
    item = db.execute("SELECT nome FROM barracas WHERE id = ?", (bid,)).fetchone()
    if item is None:
        abort(404)
    if acao == "conferida":
        db.execute("UPDATE barracas SET revisar = 0 WHERE id = ?", (bid,))
    else:
        motivo = (request.form.get("motivo") or "").strip()[:200] or None
        db.execute("UPDATE barracas SET status = ?, motivo = ?, revisar = 0, decidido_em = ?, decidido_por = ? WHERE id = ?",
                   ("aprovada" if acao == "aprovar" else "recusada", motivo if acao == "recusar" else None,
                    _agora(), g.uid, bid))
    registrar(f"{acao} barraca da loja", str(bid), item["nome"])
    db.commit()
    flash({"aprovar": "Barraca aprovada e no ar.", "recusar": "Barraca recusada. Lembra de devolver o Pix.",
           "conferida": "Mudança conferida."}[acao])
    return redirect(url_for("moderacao.painel") + "#lojas-pagas")
