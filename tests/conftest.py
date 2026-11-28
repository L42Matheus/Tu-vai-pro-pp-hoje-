"""Com TEST_DATABASE_URL, a suíte inteira roda contra um Postgres de verdade.

Cada app de teste ganha um schema limpo. Sem a variável, tudo roda no SQLite.
"""
import os
import uuid

import pytest

import app as pacote

URL = os.environ.get("TEST_DATABASE_URL")

if URL:
    _original = pacote.create_app

    def create_app(config=None):
        config = dict(config or {})
        caminho = config.get("DATABASE", "")
        schemas = create_app.schemas
        if caminho not in schemas:  # mesmo arquivo = mesmo banco (testes que reabrem o app)
            schemas[caminho] = "t_" + uuid.uuid4().hex[:12]
            import psycopg
            with psycopg.connect(URL, autocommit=True) as con:
                con.execute(f"CREATE SCHEMA {schemas[caminho]}")
        sep = "&" if "?" in URL else "?"
        config["DATABASE_URL"] = f"{URL}{sep}options=-csearch_path%3D{schemas[caminho]}"
        return _original(config)

    create_app.schemas = {}
    pacote.create_app_sqlite = _original
    pacote.create_app = create_app


def pytest_collection_modifyitems(config, items):
    if URL:
        pula = pytest.mark.skip(reason="mexe direto no arquivo SQLite")
        for item in items:
            if "sqlite" in item.keywords:
                item.add_marker(pula)


def pytest_configure(config):
    config.addinivalue_line("markers", "sqlite: teste que abre o arquivo SQLite diretamente")
