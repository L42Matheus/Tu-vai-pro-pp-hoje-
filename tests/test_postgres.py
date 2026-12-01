import os

import pytest

import app as pacote
from app import create_app
from app.db import get_db
from tests.test_cartas import pessoa
from tests.test_turmas_par import criar_turma, html

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="precisa de TEST_DATABASE_URL")


def test_copia_dados_do_sqlite_uma_vez_e_sem_conflito_de_id(tmp_path):
    caminho = str(tmp_path / "antigo.sqlite3")
    velho = pacote.create_app_sqlite({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t"})
    ana = pessoa(velho, "Ana", "ana@e.com")
    gid = criar_turma(ana, "Galera de Natal")
    ana.post(f"/bora-junto/{gid}/mensagem", data={"texto": "Bora!"})
    html(ana, "/artes")
    with velho.app_context():
        rg = get_db().execute("SELECT numero FROM usuarios WHERE id = ?", (ana.uid,)).fetchone()[0]

    novo = create_app({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t"})
    with novo.app_context():
        db = get_db()
        assert db.execute("SELECT nome FROM usuarios WHERE id = ?", (ana.uid,)).fetchone()[0] == "Ana"
        assert db.execute("SELECT numero FROM usuarios WHERE id = ?", (ana.uid,)).fetchone()[0] == rg
        assert db.execute("SELECT nome FROM grupos WHERE id = ?", (gid,)).fetchone()[0] == "Galera de Natal"
        assert db.execute("SELECT COUNT(*) FROM grupo_mensagens").fetchone()[0] == 1
    # mesma conta continua entrando, com Passe e turma
    volta = novo.test_client()
    volta.post("/entrar/demo", data={"nome": "Ana", "email": "ana@e.com"})
    assert "Galera de Natal" in html(volta, f"/bora-junto/{gid}")
    # ids novos não batem nos antigos
    nova = criar_turma(volta, "Turma nova")
    assert nova > gid
    # reiniciar o app não copia de novo nem apaga nada
    create_app({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t"})
    with novo.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM grupos WHERE nome = 'Turma nova'").fetchone()[0] == 1


def test_copia_do_postgres_de_volta_pro_sqlite_uma_vez(tmp_path):
    import os as _os
    url = _os.environ["TEST_DATABASE_URL"]
    caminho = str(tmp_path / "volta.sqlite3")
    pg_app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "x.sqlite3"), "SECRET_KEY": "t"})
    ana = pessoa(pg_app, "Ana", "ana@e.com")
    gid = criar_turma(ana, "Turma no Postgres")
    ana.post(f"/bora-junto/{gid}/mensagem", data={"texto": "Oi do Postgres"})
    pg_url = pg_app.config["DATABASE_URL"]
    novo = pacote.create_app_sqlite({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t",
                                     "COPIAR_DO_POSTGRES_URL": pg_url})
    with novo.app_context():
        db = get_db()
        assert db.execute("SELECT nome FROM grupos WHERE id = ?", (gid,)).fetchone()[0] == "Turma no Postgres"
        assert db.execute("SELECT COUNT(*) FROM grupo_mensagens").fetchone()[0] == 1
        assert db.execute("SELECT nome FROM usuarios WHERE id = ?", (ana.uid,)).fetchone()[0] == "Ana"
    # depois de copiado, o que for gravado no SQLite não é apagado num reinício
    volta = novo.test_client()
    volta.post("/entrar/demo", data={"nome": "Ana", "email": "ana@e.com"})
    criar_turma(volta, "Turma nova no SQLite")
    pacote.create_app_sqlite({"TESTING": True, "DATABASE": caminho, "SECRET_KEY": "t", "COPIAR_DO_POSTGRES_URL": pg_url})
    with novo.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM grupos WHERE nome = 'Turma nova no SQLite'").fetchone()[0] == 1
