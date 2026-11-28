from app.db import get_db


def executar(app, sql, params=()):
    """Mexe direto no banco do app (SQLite ou Postgres) a partir de um teste."""
    with app.app_context():
        db = get_db()
        db.execute(sql, params)
        db.commit()
