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
CREATE TABLE IF NOT EXISTS enquetes_inicio (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    atracao TEXT NOT NULL,
    detalhes TEXT NOT NULL DEFAULT '',
    pergunta TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('presenca', 'opiniao')),
    opcoes TEXT NOT NULL,
    inicio TEXT NOT NULL,
    fim TEXT NOT NULL CHECK (fim > inicio),
    publicada INTEGER NOT NULL DEFAULT 1,
    versao INTEGER NOT NULL DEFAULT 1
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
CREATE TABLE IF NOT EXISTS contas_email (
    email TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    senha_hash TEXT NOT NULL,
    verificado INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tentativas_auth (
    chave TEXT PRIMARY KEY,
    inicio INTEGER NOT NULL,
    total INTEGER NOT NULL
);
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
CREATE TABLE IF NOT EXISTS pedidos_correio (
    pagamento_id INTEGER PRIMARY KEY REFERENCES pagamentos(id) ON DELETE CASCADE,
    destino TEXT REFERENCES usuarios(id) ON DELETE SET NULL,
    mensagem TEXT,
    estado TEXT NOT NULL DEFAULT 'reservado' CHECK (estado IN ('reservado', 'entregue', 'credito'))
);
-- Correio elegante entre contas reais
CREATE TABLE IF NOT EXISTS cartas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    de_user TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    para_user TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    mensagem TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'match', 'recusado')),
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    respondido_em TEXT,
    CHECK (de_user != para_user)
);
CREATE INDEX IF NOT EXISTS idx_cartas_para ON cartas(para_user, status);
CREATE INDEX IF NOT EXISTS idx_cartas_de ON cartas(de_user, criado_em);
CREATE TABLE IF NOT EXISTS mensagens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    carta_id INTEGER NOT NULL REFERENCES cartas(id) ON DELETE CASCADE,
    autor TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    texto TEXT NOT NULL,
    lida INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_mensagens_carta ON mensagens(carta_id, id);
CREATE TABLE IF NOT EXISTS bloqueios (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    bloqueado_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, bloqueado_id)
);
CREATE TABLE IF NOT EXISTS denuncias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    denunciante TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    denunciado TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    carta_id INTEGER REFERENCES cartas(id) ON DELETE SET NULL,
    motivo TEXT NOT NULL,
    detalhe TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_denuncias_denunciado ON denuncias(denunciado);
-- Bora junto: chat das turmas e quem foi removido por quem criou
CREATE TABLE IF NOT EXISTS grupo_mensagens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    autor TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    texto TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_grupo_mensagens ON grupo_mensagens(grupo_id, id);
CREATE TABLE IF NOT EXISTS grupo_pedidos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    respostas TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'aprovado', 'recusado')),
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decidido_em TEXT,
    decidido_por TEXT
);
CREATE INDEX IF NOT EXISTS idx_pedidos_grupo ON grupo_pedidos(grupo_id, status);
CREATE TABLE IF NOT EXISTS grupo_removidos (
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    PRIMARY KEY (grupo_id, user_id)
);
CREATE TABLE IF NOT EXISTS grupo_reacoes (
    mensagem_id INTEGER NOT NULL REFERENCES grupo_mensagens(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    reacao TEXT NOT NULL,
    PRIMARY KEY (mensagem_id, user_id)
);
CREATE TABLE IF NOT EXISTS grupo_publicacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    autor TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL CHECK (tipo IN ('post', 'aviso', 'enquete')),
    texto TEXT NOT NULL,
    opcoes TEXT NOT NULL DEFAULT '[]',
    foto BLOB,
    edicao TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    memoria_em TEXT,
    capa INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_grupo_publicacoes ON grupo_publicacoes(grupo_id, id);
CREATE TABLE IF NOT EXISTS grupo_votos (
    publicacao_id INTEGER NOT NULL REFERENCES grupo_publicacoes(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    opcao INTEGER NOT NULL,
    PRIMARY KEY (publicacao_id, user_id)
);
-- Resenha do PP: posts da galera
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    autor TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL,
    texto TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expira_em TEXT,
    oculto INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_posts_data ON posts(oculto, criado_em);
CREATE INDEX IF NOT EXISTS idx_posts_autor ON posts(autor, criado_em);
CREATE TABLE IF NOT EXISTS look_fotos (
    post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
    jpeg BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS post_curtidas (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, post_id)
);
CREATE TABLE IF NOT EXISTS post_comentarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    autor TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    texto TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    oculto INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_comentarios_post ON post_comentarios(post_id, id);
CREATE TABLE IF NOT EXISTS conteudo_denuncias (
    denunciante TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    alvo_tipo TEXT NOT NULL CHECK (alvo_tipo IN ('post', 'comentario')),
    alvo_id INTEGER NOT NULL,
    motivo TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (denunciante, alvo_tipo, alvo_id)
);
-- Meu par: "Tenho interesse" (silencioso) e "Agora não"
CREATE TABLE IF NOT EXISTS par_interesses (
    de_user TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    para_user TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (de_user, para_user)
);
CREATE TABLE IF NOT EXISTS par_dispensados (
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    alvo TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, alvo)
);
-- Moderação
CREATE TABLE IF NOT EXISTS banidos (
    email TEXT PRIMARY KEY,
    user_id TEXT,
    motivo TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS moderacao_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    moderador TEXT NOT NULL,
    acao TEXT NOT NULL,
    alvo TEXT,
    detalhe TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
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
    "posts": [("publico", "INTEGER NOT NULL DEFAULT 0")],
    "post_curtidas": [("reacao", "TEXT NOT NULL DEFAULT 'coracao'")],
    "pagamentos": [("retorno_resenha", "TEXT")],
    "usuarios": [
        ("email", "TEXT"), ("foto", "TEXT"), ("cidade", "TEXT"), ("bio", "TEXT"),
        ("nascimento", "TEXT"), ("logado_em", "TEXT"),
        # RG Junino (brincadeira)
        ("apelido", "TEXT"), ("tipo_forrozeiro", "TEXT"), ("danca", "TEXT"),
        ("comida", "TEXT"), ("artista", "TEXT"),
        # Meu par: só aparece quem ativa e aceita as regras
        ("meu_par_ativo", "INTEGER NOT NULL DEFAULT 0"), ("objetivos", "TEXT NOT NULL DEFAULT '[]'"),
        ("regras_aceitas_em", "TEXT"),
        ("banido_em", "TEXT"), ("banido_motivo", "TEXT"),
        # preferências do Meu par (definidas no perfil)
        ("pref_idade_min", "INTEGER"), ("pref_idade_max", "INTEGER"), ("pref_cidade", "TEXT"),
    ],
    "denuncias": [("resolvida_em", "TEXT"), ("resultado", "TEXT"), ("resolvida_por", "TEXT")],
    "conteudo_denuncias": [("resolvida_em", "TEXT")],
    "mensagens": [("alerta", "TEXT")],
    "grupo_mensagens": [("alerta", "TEXT"), ("resposta_id", "INTEGER REFERENCES grupo_mensagens(id) ON DELETE SET NULL"),
                         ("mencao", "TEXT REFERENCES usuarios(id) ON DELETE SET NULL")],
    "grupos": [("quando", "TEXT"), ("onde", "TEXT"), ("criado_em", "TEXT"),
               ("aprovacao", "INTEGER NOT NULL DEFAULT 0"), ("perguntas", "TEXT NOT NULL DEFAULT '[]'"),
               ("privado", "INTEGER NOT NULL DEFAULT 0"), ("convite", "TEXT"), ("recado", "TEXT")],
    "grupo_membros": [("papel", "TEXT NOT NULL DEFAULT 'membro'"), ("leu_ate", "INTEGER NOT NULL DEFAULT 0"),
                      ("confirmou", "INTEGER NOT NULL DEFAULT 0")],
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
    # renomeações de turmas iniciais em bancos que já existem
    db.execute("""UPDATE grupos SET nome = 'Turistando no PP',
                  descricao = 'Primeira vez no São João de Campina? Chega junto e bora conhecer tudo!'
                  WHERE nome = 'Turistas de Recife' AND criador IS NULL""")
    if db.execute("SELECT COUNT(*) FROM grupos").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO grupos (nome, descricao, base_participantes, patrocinado) VALUES (?, ?, ?, ?)",
            data.GRUPOS_INICIAIS,
        )
    db.commit()
