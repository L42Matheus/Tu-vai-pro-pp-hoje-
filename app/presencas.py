"""Marcações do calendário e limite para visitantes."""

from .db import get_db

LIMITE_VISITANTE = 4


def limite_visitante_atingido(qtd: int, *, logado: bool) -> bool:
    return not logado and qtd >= LIMITE_VISITANTE


def alternar(uid: str, dia: int, *, logado: bool) -> str:
    db = get_db()
    if not logado:
        # Mantém a contagem e a gravação do visitante na mesma transação.
        db.execute("UPDATE usuarios SET id = id WHERE id = ?", (uid,))

    apagou = db.execute("DELETE FROM presencas WHERE user_id = ? AND dia = ?", (uid, dia)).rowcount
    if apagou:
        db.commit()
        return "desmarcada"

    if not logado:
        qtd = db.execute("SELECT COUNT(*) FROM presencas WHERE user_id = ?", (uid,)).fetchone()[0]
        if limite_visitante_atingido(qtd, logado=logado):
            db.commit()
            return "bloqueada"

    db.execute("INSERT INTO presencas (user_id, dia) VALUES (?, ?)", (uid, dia))
    db.commit()
    if not logado and qtd + 1 == LIMITE_VISITANTE:
        return "limite_atingido"
    return "marcada"
