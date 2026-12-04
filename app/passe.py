"""Passe do PP: compra por Pix e liberação das funções sociais."""
from __future__ import annotations

from datetime import datetime, timezone

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, url_for)

from . import data, pedidos_correio
from .db import get_db
from .pagamentos import APROVADO, CANCELADO, EXPIRADO, PENDENTE, ErroPagamento

bp = Blueprint("passe", __name__)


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


@bp.app_context_processor
def contexto_passe():
    return {"tem_passe": tem_passe() if "uid" in g else False,
            "pagamento_demo": provedor().demonstracao,
            "credito_correio": pedidos_correio.credito_disponivel(g.uid) if "uid" in g else None,
            "preco_passe": preco_formatado(),
            "preco_correio": preco_formatado(data.CORREIO_CENTAVOS)}


def preco_formatado(centavos: int = None) -> str:
    """1590 -> '15,90'"""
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


def _definir_status(pag_id: int, novo: str, anterior: str = PENDENTE):
    db = get_db()
    # Uma consulta atrasada não deve sobrescrever a confirmação de outro pedido.
    alterado = db.execute(
        """UPDATE pagamentos SET status = ?,
           aprovado_em = CASE WHEN ? = 'aprovado' THEN COALESCE(aprovado_em, ?) ELSE aprovado_em END
           WHERE id = ? AND status = ?""", (novo, novo, _agora(), pag_id, anterior))
    if alterado.rowcount and novo == APROVADO:
        pedidos_correio.entregar_se_aprovado(pag_id)
    db.commit()
    return db.execute("SELECT status FROM pagamentos WHERE id = ?", (pag_id,)).fetchone()["status"]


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
        return _definir_status(row["id"], novo)
    return novo


# ------------------------------------------------------------------ telas
@bp.get("/passe")
def pagina():
    pendente = get_db().execute(
        "SELECT * FROM pagamentos WHERE user_id = ? AND produto = ? AND status = ? ORDER BY id DESC LIMIT 1",
        (g.uid, data.PASSE["produto"], PENDENTE)).fetchone()
    if pendente is not None and _sincronizar(pendente) != PENDENTE:
        pendente = None
    from .auth import proximo_seguro
    depois = proximo_seguro(request.args.get("proximo"), url_for("main.inicio"))
    return render_template("passe.html", passe=data.PASSE, pendente=pendente, depois=depois)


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

    retorno = request.form.get("resenha")
    retorno = retorno if retorno in ("recentes", "look", "achados") else None
    db = get_db()
    p = provedor()
    passe = data.PASSE
    cur = db.execute(
        "INSERT INTO pagamentos (user_id, produto, valor_centavos, provedor, email, retorno_resenha) VALUES (?, ?, ?, ?, ?, ?)",
        (g.uid, passe["produto"], passe["preco_centavos"], p.nome, email, retorno))
    pag_id = cur.lastrowid
    db.commit()

    try:
        gerar_pix(pag_id, passe["preco_centavos"], f"{passe['nome']} - São João 2027", email)
    except ErroPagamento as e:
        current_app.logger.error("Falha ao criar Pix: %s", e)
        db.execute("DELETE FROM pagamentos WHERE id = ?", (pag_id,))
        db.commit()
        flash("Não deu pra gerar o Pix agora. Tenta de novo em instantes.")
        return redirect(url_for("passe.pagina"))

    return redirect(url_for("passe.pagamento", pag_id=pag_id))


def gerar_pix(pag_id, centavos, descricao, email):
    db = get_db()
    p = provedor()
    notificacao = None
    if p.nome == "mercadopago":
        notificacao = url_for("passe.webhook_mp", _external=True)
        if "localhost" in notificacao or "127.0.0.1" in notificacao:
            notificacao = None  # o Mercado Pago não alcança a máquina local; a tela consulta o status
    cobranca = p.criar_pix(centavos, descricao, email, f"tuvai-{pag_id}", notificacao)
    # A mesma referência pode ser retomada após falha de rede.
    gravado = db.execute(
        """UPDATE pagamentos SET externo_id = ?, pix_copia_cola = ?, qr_base64 = ?, expira_em = ?
           WHERE id = ? AND externo_id IS NULL""",
        (cobranca.externo_id, cobranca.pix_copia_cola, cobranca.qr_base64, cobranca.expira_em, pag_id))
    if gravado.rowcount and cobranca.status != PENDENTE:
        _definir_status(pag_id, cobranca.status)
    else:
        db.commit()


@bp.post("/correio/pagamento/<int:pag_id>/pix")
def iniciar_pix_correio(pag_id):
    row = _pagamento_do_usuario(pag_id)
    if row["produto"] != data.CORREIO_PRODUTO:
        abort(404)
    if row["status"] == PENDENTE and not row["externo_id"]:
        if row["provedor"] != provedor().nome:
            _definir_status(pag_id, CANCELADO)
        else:
            try:
                gerar_pix(pag_id, row["valor_centavos"], "Correio elegante do PP", row["email"])
            except ErroPagamento as e:
                current_app.logger.warning("Falha ao gerar Pix do correio %s: %s", pag_id, e)
                flash("Não deu pra gerar o Pix agora. Teu bilhete ficou salvo.")
    return redirect(url_for("passe.pagamento", pag_id=pag_id))


@bp.get("/passe/pagamento/<int:pag_id>")
def pagamento(pag_id):
    row = _pagamento_do_usuario(pag_id)
    status = _sincronizar(row)
    if row["produto"] == data.CORREIO_PRODUTO:
        pedido = get_db().execute(
            """SELECT pc.*, u.nome FROM pedidos_correio pc LEFT JOIN usuarios u ON u.id = pc.destino
               WHERE pagamento_id = ?""", (pag_id,)).fetchone()
        return render_template("pagamento.html", pag=row, status=status, bilhete=True, pedido=pedido)
    if status == APROVADO:
        if row["retorno_resenha"]:
            return redirect(url_for("main.participar_resenha", filtro=row["retorno_resenha"]))
        return render_template("passe_ok.html", passe=data.PASSE, nome=g.usuario["nome"])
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
        from .lojista import webhook_mercadopago  # pagamento do plano de uma barraca?
        try:
            webhook_mercadopago(str(externo))
        except ErroPagamento as e:
            current_app.logger.warning("Webhook: falha ao consultar barraca %s: %s", externo, e)
            return "", 500
        return "", 200
    try:
        novo = provedor().consultar(str(externo))
    except ErroPagamento as e:
        current_app.logger.warning("Webhook: falha ao consultar %s: %s", externo, e)
        return "", 500  # o Mercado Pago tenta de novo
    if novo != row["status"]:
        _definir_status(row["id"], novo, row["status"])
    return "", 200
