"""Passe do PP: compra por Pix e liberação das funções sociais."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, url_for)

from . import data
from .db import get_db
from .pagamentos import APROVADO, CANCELADO, EXPIRADO, PENDENTE, ErroPagamento

bp = Blueprint("passe", __name__)
DIAS_ARREPENDIMENTO = 7


# ------------------------------------------------------------------ consulta e bloqueio
def provedor():
    return current_app.extensions["pagamentos"]


def tem_passe(uid: str = None) -> bool:
    uid = uid or g.get("uid")
    if not uid:
        return False
    return get_db().execute(
        "SELECT 1 FROM pagamentos WHERE user_id = ? AND produto = ? AND status = ?",
        (uid, data.PASSE["produto"], APROVADO)).fetchone() is not None


def passe_ativo(uid: str = None):
    uid = uid or g.get("uid")
    return get_db().execute(
        "SELECT * FROM pagamentos WHERE user_id = ? AND produto = ? AND status = ? ORDER BY id DESC LIMIT 1",
        (uid, data.PASSE["produto"], APROVADO)).fetchone()


def pode_reembolsar(pag) -> bool:
    """Direito de arrependimento: até 7 dias depois da aprovação."""
    if pag is None or not pag["aprovado_em"]:
        return False
    aprovado = datetime.fromisoformat(pag["aprovado_em"])
    if aprovado.tzinfo is None:
        aprovado = aprovado.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - aprovado <= timedelta(days=DIAS_ARREPENDIMENTO)


@bp.app_context_processor
def contexto_passe():
    return {"tem_passe": tem_passe() if "uid" in g else False,
            "pagamento_demo": provedor().demonstracao,
            "preco_passe": preco_formatado(),
            "preco_reais": data.PASSE["preco_centavos"] // 100,
            "preco_centavos_str": f"{data.PASSE['preco_centavos'] % 100:02d}"}


def preco_formatado(centavos: int = None) -> str:
    """1490 -> '14,90'"""
    centavos = data.PASSE["preco_centavos"] if centavos is None else centavos
    return f"{centavos // 100},{centavos % 100:02d}"


# ------------------------------------------------------------------ helpers
def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pagamento_do_usuario(pag_id: int):
    row = get_db().execute("SELECT * FROM pagamentos WHERE id = ? AND user_id = ?", (pag_id, g.uid)).fetchone()
    if row is None:
        abort(404)
    return row


def _definir_status(pag_id: int, novo: str):
    db = get_db()
    if novo == APROVADO:
        db.execute("UPDATE pagamentos SET status = ?, aprovado_em = COALESCE(aprovado_em, ?) WHERE id = ?",
                   (novo, _agora(), pag_id))
    else:
        # Estorno/contestação vindo do provedor revoga o passe. (A expiração só
        # é aplicada a pendentes, em _sincronizar, então não afeta aprovados.)
        db.execute("UPDATE pagamentos SET status = ? WHERE id = ?", (novo, pag_id))
    db.commit()


def _sincronizar(row) -> str:
    """Atualiza o status de um pagamento pendente consultando o provedor."""
    if row["status"] != PENDENTE:
        return row["status"]
    novo = PENDENTE
    if row["provedor"] == provedor().nome and row["externo_id"]:
        try:
            novo = provedor().consultar(row["externo_id"])
        except ErroPagamento as e:
            current_app.logger.warning("Falha ao consultar pagamento %s: %s", row["id"], e)
    if novo == PENDENTE and row["expira_em"] and row["expira_em"] < _agora():
        novo = EXPIRADO
    if novo != row["status"]:
        _definir_status(row["id"], novo)
    return novo


# ------------------------------------------------------------------ telas
@bp.get("/passe")
def pagina():
    pendente = get_db().execute(
        "SELECT * FROM pagamentos WHERE user_id = ? AND status = ? ORDER BY id DESC LIMIT 1",
        (g.uid, PENDENTE)).fetchone()
    if pendente is not None and _sincronizar(pendente) != PENDENTE:
        pendente = None
    return render_template("passe.html", passe=data.PASSE, pendente=pendente)


@bp.post("/passe/comprar")
def comprar():
    from .auth import esta_logado
    if not esta_logado():
        return redirect(url_for("auth.entrar", proximo=url_for("passe.pagina")))
    if tem_passe():
        return redirect(url_for("passe.pagina"))
    email = g.usuario["email"]
    if request.form.get("aceite") != "sim":
        flash("Pra comprar, confirma que leu as condições do Passe.")
        return redirect(url_for("passe.pagina"))

    db = get_db()
    p = provedor()
    passe = data.PASSE
    cur = db.execute(
        "INSERT INTO pagamentos (user_id, produto, valor_centavos, provedor, email) VALUES (?, ?, ?, ?, ?)",
        (g.uid, passe["produto"], passe["preco_centavos"], p.nome, email))
    pag_id = cur.lastrowid
    db.commit()

    notificacao = None
    if p.nome == "mercadopago":
        notificacao = url_for("passe.webhook_mp", _external=True)
        if "localhost" in notificacao or "127.0.0.1" in notificacao:
            notificacao = None  # o Mercado Pago não alcança a máquina local; a tela consulta o status
    try:
        cobranca = p.criar_pix(passe["preco_centavos"], f"{passe['nome']} - São João 2027",
                               email, f"tuvai-{pag_id}", notificacao)
    except ErroPagamento as e:
        current_app.logger.error("Falha ao criar Pix: %s", e)
        db.execute("DELETE FROM pagamentos WHERE id = ?", (pag_id,))
        db.commit()
        flash("Não deu pra gerar o Pix agora. Tenta de novo em instantes.")
        return redirect(url_for("passe.pagina"))

    db.execute(
        "UPDATE pagamentos SET externo_id = ?, status = ?, pix_copia_cola = ?, qr_base64 = ?, expira_em = ? WHERE id = ?",
        (cobranca.externo_id, cobranca.status, cobranca.pix_copia_cola, cobranca.qr_base64, cobranca.expira_em, pag_id))
    db.commit()
    return redirect(url_for("passe.pagamento", pag_id=pag_id))


@bp.get("/passe/pagamento/<int:pag_id>")
def pagamento(pag_id):
    row = _pagamento_do_usuario(pag_id)
    status = _sincronizar(row)
    if status == APROVADO:
        return render_template("passe_ok.html", passe=data.PASSE)
    return render_template("pagamento.html", pag=row, status=status, passe=data.PASSE)


@bp.get("/passe/pagamento/<int:pag_id>/status")
def status_pagamento(pag_id):
    return jsonify(status=_sincronizar(_pagamento_do_usuario(pag_id)))


@bp.post("/passe/pagamento/<int:pag_id>/simular")
def simular(pag_id):
    """Só existe no modo demonstração: aprova o pagamento sem cobrar nada."""
    row = _pagamento_do_usuario(pag_id)
    if not provedor().demonstracao or row["provedor"] != "simulado":
        abort(404)
    if row["status"] == PENDENTE:
        _definir_status(pag_id, APROVADO)
    return redirect(url_for("passe.pagamento", pag_id=pag_id))


@bp.post("/passe/reembolso")
def reembolso():
    from .auth import esta_logado
    if not esta_logado():
        abort(404)
    pag = passe_ativo()
    if not pode_reembolsar(pag):
        flash("O prazo de 7 dias pra reembolso já passou.")
        return redirect(url_for("auth.perfil"))
    try:
        if pag["provedor"] == provedor().nome and pag["externo_id"]:
            provedor().reembolsar(pag["externo_id"])
    except ErroPagamento as e:
        current_app.logger.error("Falha no reembolso %s: %s", pag["id"], e)
        flash("Não deu pra fazer o reembolso agora. Tenta de novo em instantes.")
        return redirect(url_for("auth.perfil"))
    _definir_status(pag["id"], CANCELADO)
    flash(f"Reembolso pedido: os R$ {preco_formatado(pag['valor_centavos'])} voltam pela mesma conta do Pix.")
    return redirect(url_for("auth.perfil"))


# ------------------------------------------------------------------ webhook
@bp.post("/webhooks/mercadopago")
def webhook_mp():
    """Recebe o aviso do Mercado Pago. Não confia no corpo: consulta a API."""
    corpo = request.get_json(silent=True) or {}
    tipo = corpo.get("type") or corpo.get("topic") or request.args.get("type") or request.args.get("topic")
    externo = (corpo.get("data") or {}).get("id") or request.args.get("data.id") or request.args.get("id")
    if tipo != "payment" or not externo or provedor().nome != "mercadopago":
        return "", 200
    row = get_db().execute(
        "SELECT * FROM pagamentos WHERE provedor = 'mercadopago' AND externo_id = ?", (str(externo),)).fetchone()
    if row is None:
        return "", 200
    try:
        novo = provedor().consultar(str(externo))
    except ErroPagamento as e:
        current_app.logger.warning("Webhook: falha ao consultar %s: %s", externo, e)
        return "", 500  # o Mercado Pago tenta de novo
    if novo != row["status"]:
        _definir_status(row["id"], novo)
    return "", 200
