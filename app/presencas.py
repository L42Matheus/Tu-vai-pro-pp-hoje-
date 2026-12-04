"""Marcações do calendário: sem o Passe do PP, dá pra marcar só LIMITE_SEM_PASSE dias."""

from .db import get_db

LIMITE_SEM_PASSE = 3
LIMITE_VISITANTE = LIMITE_SEM_PASSE  # nome antigo


def limite_visitante_atingido(qtd: int, *, liberado: bool) -> bool:
    return not liberado and qtd >= LIMITE_SEM_PASSE


def alternar(uid: str, dia: int, *, liberado: bool) -> str:
    """liberado = tem o Passe do PP (calendário completo)."""
    db = get_db()
    if not liberado:
        # Mantém a contagem e a gravação do visitante na mesma transação.
        db.execute("UPDATE usuarios SET id = id WHERE id = ?", (uid,))

    apagou = db.execute("DELETE FROM presencas WHERE user_id = ? AND dia = ?", (uid, dia)).rowcount
    if apagou:
        db.commit()
        return "desmarcada"

    if not liberado:
        qtd = db.execute("SELECT COUNT(*) FROM presencas WHERE user_id = ?", (uid,)).fetchone()[0]
        if limite_visitante_atingido(qtd, liberado=liberado):
            db.commit()
            return "bloqueada"

    db.execute("INSERT INTO presencas (user_id, dia) VALUES (?, ?)", (uid, dia))
    db.commit()
    if not liberado and qtd + 1 == LIMITE_SEM_PASSE:
        return "limite_atingido"
    return "marcada"
