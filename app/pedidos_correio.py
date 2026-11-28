"""Reserva do bilhete e entrega após a confirmação do Pix."""
from . import cartas, data
from .db import get_db


def credito_disponivel(uid):
    return get_db().execute(
        """SELECT p.id FROM pedidos_correio pc JOIN pagamentos p ON p.id = pc.pagamento_id
           WHERE p.user_id = ? AND p.status = 'aprovado' AND pc.estado = 'credito'
           ORDER BY p.id LIMIT 1""", (uid,)).fetchone()


def pendentes(uid):
    return get_db().execute(
        """SELECT p.id, u.nome FROM pagamentos p JOIN pedidos_correio pc ON pc.pagamento_id = p.id
           LEFT JOIN usuarios u ON u.id = pc.destino
           WHERE p.user_id = ? AND p.status = 'pendente' ORDER BY p.id DESC""", (uid,)).fetchall()


def reservar(uid, destino, mensagem, provedor, email, usar_credito):
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        cartas.validar_envio(uid, destino, mensagem)
        existente = db.execute(
            """SELECT p.id FROM pedidos_correio pc JOIN pagamentos p ON p.id = pc.pagamento_id
               WHERE p.user_id = ? AND pc.destino = ? AND p.status = 'pendente'""",
            (uid, destino)).fetchone()
        if existente:
            pag_id = existente["id"]
        elif usar_credito:
            credito = credito_disponivel(uid)
            if not credito:
                raise cartas.ErroCarta("Esse crédito já foi usado. Confere teus correios.")
            pag_id = credito["id"]
            db.execute("UPDATE pedidos_correio SET destino = ?, mensagem = ?, estado = 'reservado' WHERE pagamento_id = ?",
                       (destino, mensagem, pag_id))
            entregar_se_aprovado(pag_id)
        else:
            pag_id = db.execute(
                "INSERT INTO pagamentos (user_id, produto, valor_centavos, provedor, email) VALUES (?, ?, ?, ?, ?)",
                (uid, data.CORREIO_PRODUTO, data.CORREIO_CENTAVOS, provedor, email)).lastrowid
            db.execute("INSERT INTO pedidos_correio (pagamento_id, destino, mensagem) VALUES (?, ?, ?)",
                       (pag_id, destino, mensagem))
        db.commit()
        return pag_id
    except Exception:
        db.rollback()
        raise


def entregar_se_aprovado(pag_id):
    # O chamador já obteve a trava de escrita ao aprovar o Pix ou reservar o crédito.
    db = get_db()
    pedido = db.execute(
        """SELECT p.user_id, pc.destino, pc.mensagem FROM pedidos_correio pc
           JOIN pagamentos p ON p.id = pc.pagamento_id
           WHERE p.id = ? AND p.status = 'aprovado' AND pc.estado = 'reservado'""", (pag_id,)).fetchone()
    if not pedido:
        return
    de, para, mensagem = pedido
    # As duas pessoas precisam continuar elegíveis quando o banco confirmar.
    if para and de in {p["id"] for p in cartas.pessoas_reais(para)}:
        try:
            cartas.validar_envio(de, para, mensagem)
        except cartas.ErroCarta:
            pass
        else:
            cartas.entregar(de, para, mensagem)
            db.execute("UPDATE pedidos_correio SET estado = 'entregue', mensagem = NULL WHERE pagamento_id = ?", (pag_id,))
            return
    db.execute("UPDATE pedidos_correio SET estado = 'credito', destino = NULL, mensagem = NULL WHERE pagamento_id = ?",
               (pag_id,))
