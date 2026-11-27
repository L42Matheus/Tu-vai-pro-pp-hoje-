"""Banco SQLite local (versão 0.1: um usuário anônimo por navegador)."""
import sqlite3

from flask import current_app, g

from . import data

SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL DEFAULT 'Forrozeiro(a)',
    total_dias INTEGER NOT NULL DEFAULT 30,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS presencas (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    dia INTEGER NOT NULL,
    PRIMARY KEY (user_id, dia)
);
CREATE TABLE IF NOT EXISTS correios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    perfil_id INTEGER NOT NULL,
    mensagem TEXT NOT NULL,
    direcao TEXT NOT NULL CHECK (direcao IN ('enviado', 'recebido')),
    status TEXT NOT NULL CHECK (status IN ('pendente', 'aguardando', 'match', 'recusado')),
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS grupos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    descricao TEXT NOT NULL,
    base_participantes INTEGER NOT NULL DEFAULT 0,
    patrocinado INTEGER NOT NULL DEFAULT 0,
    criador TEXT REFERENCES usuarios(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS grupo_membros (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, grupo_id)
);
CREATE TABLE IF NOT EXISTS interesses (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    interesse TEXT NOT NULL,
    PRIMARY KEY (user_id, interesse)
);
CREATE TABLE IF NOT EXISTS missoes_feitas (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    missao_id TEXT NOT NULL,
    PRIMARY KEY (user_id, missao_id)
);
CREATE TABLE IF NOT EXISTS votos (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    enquete_id TEXT NOT NULL,
    opcao INTEGER NOT NULL,
    PRIMARY KEY (user_id, enquete_id)
);
CREATE TABLE IF NOT EXISTS identidades (
    provedor TEXT NOT NULL,
    sub TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    email TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (provedor, sub)
);
CREATE INDEX IF NOT EXISTS idx_identidades_user ON identidades(user_id);
CREATE TABLE IF NOT EXISTS pagamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    produto TEXT NOT NULL,
    valor_centavos INTEGER NOT NULL,
    provedor TEXT NOT NULL,
    externo_id TEXT,
    email TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pendente'
        CHECK (status IN ('pendente', 'aprovado', 'cancelado', 'expirado')),
    pix_copia_cola TEXT,
    qr_base64 TEXT,
    expira_em TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aprovado_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_pagamentos_user ON pagamentos(user_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pagamentos_externo ON pagamentos(provedor, externo_id);
CREATE TABLE IF NOT EXISTS curtidas (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    meme_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, meme_id)
);
"""


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# Colunas adicionadas depois da v0.1 (bancos já existentes ganham via ALTER TABLE)
COLUNAS_NOVAS = {
    "usuarios": [
        ("email", "TEXT"), ("foto", "TEXT"), ("cidade", "TEXT"), ("bio", "TEXT"),
        ("nascimento", "TEXT"), ("logado_em", "TEXT"),
    ],
}


def migrar(db):
    for tabela, colunas in COLUNAS_NOVAS.items():
        existentes = {r["name"] for r in db.execute(f"PRAGMA table_info({tabela})")}
        for nome, tipo in colunas:
            if nome not in existentes:
                db.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    migrar(db)
    if db.execute("SELECT COUNT(*) FROM grupos").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO grupos (nome, descricao, base_participantes, patrocinado) VALUES (?, ?, ?, ?)",
            data.GRUPOS_INICIAIS,
        )
    db.commit()
