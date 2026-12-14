"""Banco do app: Postgres em produção (DATABASE_URL) e SQLite local/testes.

O código das telas escreve SQL no dialeto do SQLite (placeholders "?",
INSERT OR IGNORE, CURRENT_TIMESTAMP...). Quando há DATABASE_URL, a camada
abaixo traduz esse SQL para o Postgres e imita a interface do sqlite3
(row["coluna"], row[0], cursor.lastrowid), assim as telas não mudam.
"""
import functools
from decimal import Decimal
import os
import re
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
CREATE TABLE IF NOT EXISTS city_previas (
    ip TEXT NOT NULL,
    criado_em REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS city_previas_ip ON city_previas (ip, criado_em);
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
-- Temas do chat da turma: cada assunto num bloco (tema 0 = Geral)
CREATE TABLE IF NOT EXISTS grupo_temas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    titulo TEXT NOT NULL,
    criador TEXT REFERENCES usuarios(id) ON DELETE SET NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_grupo_temas ON grupo_temas(grupo_id, id);
CREATE TABLE IF NOT EXISTS grupo_leituras (
    grupo_id INTEGER NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tema INTEGER NOT NULL DEFAULT 0,
    leu_ate INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (grupo_id, user_id, tema)
);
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
-- PP Market: lojas cadastradas pelos próprios vendedores (aparecem depois da moderação)
CREATE TABLE IF NOT EXISTS lojas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dono TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descricao TEXT NOT NULL,
    preco_desde TEXT,
    onde TEXT,
    whatsapp TEXT,
    instagram TEXT,
    foto BLOB,
    status TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'aprovada', 'recusada')),
    motivo TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT,
    decidido_em TEXT,
    decidido_por TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lojas_dono ON lojas(dono);
CREATE INDEX IF NOT EXISTS idx_lojas_status ON lojas(status, categoria);
-- PP City: pontos fixos do mapa (palcos, banheiros, entradas...), marcados pela moderação
CREATE TABLE IF NOT EXISTS city_pontos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    tipo TEXT NOT NULL,
    descricao TEXT,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    criado_por TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS city_denuncias (
    ponto_id INTEGER NOT NULL REFERENCES city_pontos(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    motivo TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (ponto_id, user_id)
);
-- Área da loja: contas de lojista (separadas das contas de usuário), barracas, cardápio e pagamento do plano
CREATE TABLE IF NOT EXISTS lojistas (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    nome TEXT NOT NULL,
    senha_hash TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    logado_em TEXT
);
CREATE TABLE IF NOT EXISTS barracas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lojista_id TEXT NOT NULL REFERENCES lojistas(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descricao TEXT NOT NULL,
    onde TEXT,
    whatsapp TEXT,
    instagram TEXT,
    logo BLOB,
    plano TEXT NOT NULL DEFAULT 'barraca',
    preco_centavos INTEGER,
    status TEXT NOT NULL DEFAULT 'rascunho' CHECK (status IN ('rascunho', 'em_analise', 'aprovada', 'recusada')),
    revisar INTEGER NOT NULL DEFAULT 0,
    motivo TEXT,
    lat REAL,
    lon REAL,
    visitas INTEGER NOT NULL DEFAULT 0,
    cliques INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT,
    pago_em TEXT,
    decidido_em TEXT,
    decidido_por TEXT
);
CREATE INDEX IF NOT EXISTS idx_barracas_lojista ON barracas(lojista_id);
CREATE INDEX IF NOT EXISTS idx_barracas_status ON barracas(status, categoria);
CREATE TABLE IF NOT EXISTS barraca_itens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    barraca_id INTEGER NOT NULL REFERENCES barracas(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    preco TEXT,
    descricao TEXT,
    destaque INTEGER NOT NULL DEFAULT 0,
    esgotado INTEGER NOT NULL DEFAULT 0,
    ordem INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_barraca_itens ON barraca_itens(barraca_id, ordem);
CREATE TABLE IF NOT EXISTS barraca_pagamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    barraca_id INTEGER NOT NULL REFERENCES barracas(id) ON DELETE CASCADE,
    plano TEXT NOT NULL,
    valor_centavos INTEGER NOT NULL,
    provedor TEXT NOT NULL,
    externo_id TEXT,
    status TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'aprovado', 'cancelado', 'expirado')),
    pix_copia_cola TEXT,
    qr_base64 TEXT,
    expira_em TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aprovado_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_barraca_pagamentos ON barraca_pagamentos(barraca_id, status);
-- Moderação
-- Meu par: selfie com gesto, conferida pela moderação (a foto é apagada depois da decisão)
CREATE TABLE IF NOT EXISTS verificacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    gesto TEXT NOT NULL,
    selfie BLOB,
    status TEXT NOT NULL DEFAULT 'pendente',
    motivo TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revisado_em TEXT,
    revisado_por TEXT
);
CREATE INDEX IF NOT EXISTS idx_verificacoes_status ON verificacoes(status, id);
CREATE INDEX IF NOT EXISTS idx_verificacoes_user ON verificacoes(user_id, id);
CREATE TABLE IF NOT EXISTS banidos (
    email TEXT PRIMARY KEY,
    user_id TEXT,
    motivo TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS contatos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assunto TEXT NOT NULL,
    mensagem TEXT NOT NULL,
    email TEXT,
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


def usa_postgres() -> bool:
    return bool(current_app.config.get("DATABASE_URL"))


# As turmas iniciais não têm criador nem data de criação.
TURMA_DA_COMUNIDADE_SQL = "(gr.criador IS NOT NULL OR gr.criado_em IS NOT NULL)"


def get_db():
    if "db" not in g:
        if usa_postgres():
            g.db = ConexaoPG(current_app.config["DATABASE_URL"])
        else:
            g.db = sqlite3.connect(current_app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ------------------------------------------------------------------ Postgres
AGORA_PG = "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')"
TABELAS_COM_ID = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \(\s*id INTEGER PRIMARY KEY AUTOINCREMENT", SCHEMA))


@functools.lru_cache(maxsize=1024)
def traduzir(sql: str) -> tuple:
    """SQL do SQLite -> Postgres. Devolve (sql, tabela_para_lastrowid)."""
    if sql.strip().upper() == "BEGIN IMMEDIATE":
        # no SQLite isso trava escritas concorrentes; no Postgres, um lock da transação faz o mesmo
        return "SELECT pg_advisory_xact_lock(4243)", None
    sql = sql.replace("%", "%%")
    partes = re.split(r"('(?:[^']|'')*')", sql)  # não mexe dentro de strings
    for i in range(0, len(partes), 2):
        t = partes[i].replace("?", "%s")
        t = re.sub(r"\bCURRENT_TIMESTAMP\b", AGORA_PG, t)
        t = t.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        t = re.sub(r"\bINTEGER\b", "BIGINT", t)
        t = re.sub(r"\bREAL\b", "DOUBLE PRECISION", t)  # coordenadas do mapa precisam de precisão
        t = re.sub(r"\bBLOB\b", "BYTEA", t)
        partes[i] = t
    sql = "".join(partes)
    ignorar = re.match(r"\s*INSERT OR IGNORE INTO", sql, re.I)
    if ignorar:
        sql = re.sub(r"INSERT OR IGNORE INTO", "INSERT INTO", sql, count=1, flags=re.I)
        m = re.search(r"\sRETURNING\s", sql, re.I)
        sql = (sql[:m.start()] + " ON CONFLICT DO NOTHING" + sql[m.start():]) if m else sql.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    tabela = None
    m = re.match(r"\s*INSERT INTO (\w+)", sql, re.I)
    if m and m.group(1) in TABELAS_COM_ID and not re.search(r"\bRETURNING\b", sql, re.I):
        sql = sql.rstrip().rstrip(";") + " RETURNING id"
        tabela = m.group(1)
    return sql, tabela


def _valor(v):
    if isinstance(v, memoryview):
        return bytes(v)
    if isinstance(v, Decimal):  # SUM() no Postgres vem como numeric
        return int(v) if v == v.to_integral_value() else float(v)
    return v


class Linha:
    """Imita sqlite3.Row: linha["coluna"], linha[0], dict(linha)."""
    __slots__ = ("_cols", "_vals")

    def __init__(self, cols, vals):
        self._cols = cols
        self._vals = tuple(_valor(v) for v in vals)

    def __getitem__(self, chave):
        if isinstance(chave, (int, slice)):
            return self._vals[chave]
        return self._vals[self._cols[chave]]

    def keys(self):
        return list(self._cols)

    def __iter__(self):
        return iter(self._vals)

    def __len__(self):
        return len(self._vals)

    def __eq__(self, outro):
        return tuple(self) == tuple(outro)

    def __repr__(self):
        return f"Linha({dict(zip(self._cols, self._vals))})"


class CursorPG:
    def __init__(self, cur, tabela_id=None):
        self._cur = cur
        self.lastrowid = None
        self.rowcount = cur.rowcount
        self._cols = {d.name: i for i, d in enumerate(cur.description)} if cur.description else None
        if tabela_id and self._cols is not None:
            row = cur.fetchone()
            self.lastrowid = row[0] if row else None
            self._cols = None  # o RETURNING id foi nosso, não do chamador

    def _linha(self, vals):
        return Linha(self._cols, vals) if vals is not None else None

    def fetchone(self):
        return self._linha(self._cur.fetchone()) if self._cols is not None else None

    def fetchall(self):
        return [self._linha(v) for v in self._cur.fetchall()] if self._cols is not None else []

    def __iter__(self):
        return iter(self.fetchall())


def _params(params):
    return tuple(int(p) if isinstance(p, bool) else p for p in (params or ()))


class ConexaoPG:
    def __init__(self, url):
        import psycopg
        self._con = psycopg.connect(url)

    def execute(self, sql, params=()):
        texto, tabela = traduzir(sql)
        cur = self._con.cursor()
        cur.execute(texto, _params(params), prepare=False)
        return CursorPG(cur, tabela)

    def executemany(self, sql, seq):
        texto, _ = traduzir(sql)
        texto = re.sub(r" RETURNING id$", "", texto)
        with self._con.cursor() as cur:
            cur.executemany(texto, [_params(p) for p in seq])

    def executescript(self, script):
        script = re.sub(r"--[^\n]*", "", script)
        for comando in script.split(";"):
            if comando.strip():
                self.execute(comando)

    def commit(self):
        self._con.commit()

    def rollback(self):
        self._con.rollback()

    def close(self):
        self._con.close()


# Colunas adicionadas depois da v0.1 (bancos já existentes ganham via ALTER TABLE)
COLUNAS_NOVAS = {
    "posts": [("publico", "INTEGER NOT NULL DEFAULT 0")],
    "look_fotos": [("mini", "BLOB"),  # miniatura WebP pro feed (a foto inteira só abre no post)
                   ("chave", "TEXT")],  # pasta da foto no bucket (posts/<id>); com ela, jpeg fica vazio
    "grupo_publicacoes": [("foto_chave", "TEXT")],  # foto do mural no bucket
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
        # número do RG Junino (fixo por conta)
        ("numero", "INTEGER"),
        ("pp_city_prazo_visita", "REAL"),
        # Meu par: verificação por selfie aprovada pela moderação
        ("verificado_em", "TEXT"),
    ],
    "denuncias": [("resolvida_em", "TEXT"), ("resultado", "TEXT"), ("resolvida_por", "TEXT")],
    # PP City: barracas marcadas pela galera (aparecem na hora; 3 denúncias escondem até a moderação revisar)
    "city_pontos": [("origem", "TEXT NOT NULL DEFAULT 'moderacao'"), ("oculto", "INTEGER NOT NULL DEFAULT 0"),
                    ("revisado", "INTEGER NOT NULL DEFAULT 0"), ("whatsapp", "TEXT")],
    "conteudo_denuncias": [("resolvida_em", "TEXT")],
    "mensagens": [("alerta", "TEXT")],
    "grupo_mensagens": [("alerta", "TEXT"), ("resposta_id", "INTEGER REFERENCES grupo_mensagens(id) ON DELETE SET NULL"),
                         ("mencao", "TEXT REFERENCES usuarios(id) ON DELETE SET NULL"),
                         ("tema_id", "INTEGER REFERENCES grupo_temas(id) ON DELETE CASCADE")],
    "grupos": [("quando", "TEXT"), ("onde", "TEXT"), ("criado_em", "TEXT"),
               ("aprovacao", "INTEGER NOT NULL DEFAULT 0"), ("perguntas", "TEXT NOT NULL DEFAULT '[]'"),
               ("privado", "INTEGER NOT NULL DEFAULT 0"), ("convite", "TEXT"), ("recado", "TEXT")],
    "grupo_membros": [("papel", "TEXT NOT NULL DEFAULT 'membro'"), ("leu_ate", "INTEGER NOT NULL DEFAULT 0"),
                      ("confirmou", "INTEGER NOT NULL DEFAULT 0")],
}


def colunas_de(db, tabela) -> set:
    if isinstance(db, ConexaoPG):
        return {r[0] for r in db.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = ?",
            (tabela,))}
    return {r["name"] for r in db.execute(f"PRAGMA table_info({tabela})")}


def migrar(db):
    for tabela, colunas in COLUNAS_NOVAS.items():
        existentes = colunas_de(db, tabela)
        for nome, tipo in colunas:
            if nome not in existentes:
                db.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")


TABELAS_EM_ORDEM = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA)


def copiar_do_sqlite(db, caminho) -> bool:
    """Leva os dados do SQLite antigo (volume /data) pro Postgres, uma vez só.

    Só copia se o Postgres ainda não tem nenhum usuário: nunca sobrescreve nada.
    """
    if not caminho or not os.path.exists(caminho):
        return False
    db.execute("CREATE TABLE IF NOT EXISTS ppz_meta (chave TEXT PRIMARY KEY, valor TEXT)")
    if db.execute("SELECT 1 FROM ppz_meta WHERE chave = 'copiado_do_sqlite'").fetchone():
        return False
    if db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]:
        return False
    antigo = sqlite3.connect(caminho)
    antigo.row_factory = sqlite3.Row
    try:
        existentes = {r[0] for r in antigo.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "usuarios" not in existentes:
            return False
        for tabela in TABELAS_EM_ORDEM:
            if tabela not in existentes:
                continue
            db.execute(f"DELETE FROM {tabela}")  # tira as turmas iniciais criadas no banco vazio
            destino = colunas_de(db, tabela)
            cols = [c["name"] for c in antigo.execute(f"PRAGMA table_info({tabela})") if c["name"] in destino]
            extra = ", rowid AS numero_antigo" if tabela == "usuarios" and "numero" in destino else ""
            linhas = antigo.execute(f"SELECT {', '.join(cols)}{extra} FROM {tabela} ORDER BY rowid").fetchall()
            if extra:
                i = cols.index("numero") if "numero" in cols else None
                nomes = cols if i is not None else cols + ["numero"]
                valores = []
                for r in linhas:
                    v = list(r)[:len(cols)]
                    num = (v[i] if i is not None else None) or r["numero_antigo"]
                    if i is not None:
                        v[i] = num
                    else:
                        v.append(num)
                    valores.append(v)
            else:
                nomes, valores = cols, [tuple(r) for r in linhas]
            if valores:
                marcas = ", ".join("?" for _ in nomes)
                db.executemany(f"INSERT INTO {tabela} ({', '.join(nomes)}) VALUES ({marcas})", valores)
            if tabela in TABELAS_COM_ID:
                db.execute(f"SELECT setval(pg_get_serial_sequence('{tabela}', 'id'), "
                           f"COALESCE((SELECT MAX(id) FROM {tabela}), 0) + 1, false)")
        db.execute("INSERT INTO ppz_meta (chave, valor) VALUES ('copiado_do_sqlite', ?)", (caminho,))
        return True
    finally:
        antigo.close()


def copiar_do_postgres(db, url) -> bool:
    """Traz de volta pro SQLite tudo que está no Postgres (uma vez só; usado pra desligar o Postgres).

    Roda numa transação travada: com vários workers subindo juntos, só um copia e os outros veem a marca.
    Se o Postgres não responder, levanta erro e o app não sobe — assim nada novo é gravado no SQLite
    antes da cópia (que apagaria o que foi gravado).
    """
    db.execute("CREATE TABLE IF NOT EXISTS ppz_meta (chave TEXT PRIMARY KEY, valor TEXT)")
    db.commit()
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM ppz_meta WHERE chave = 'copiado_do_postgres'").fetchone():
        db.commit()
        return False
    import psycopg
    with psycopg.connect(url, connect_timeout=15) as pg:
        existentes = {r[0] for r in pg.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")}
        db.execute("PRAGMA defer_foreign_keys = ON")
        for tabela in reversed(TABELAS_EM_ORDEM):
            db.execute(f"DELETE FROM {tabela}")
        for tabela in TABELAS_EM_ORDEM:
            if tabela not in existentes:
                continue
            destino = {r["name"] for r in db.execute(f"PRAGMA table_info({tabela})")}
            cur = pg.execute(f"SELECT * FROM {tabela}")
            cols = [d.name for d in cur.description if d.name in destino]
            idx = [i for i, d in enumerate(cur.description) if d.name in destino]
            linhas = [tuple(bytes(v[i]) if isinstance(v[i], memoryview) else v[i] for i in idx) for v in cur.fetchall()]
            if linhas:
                db.executemany(f"INSERT INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", linhas)
    db.execute("INSERT INTO ppz_meta (chave, valor) VALUES ('copiado_do_postgres', CURRENT_TIMESTAMP)")
    db.commit()
    return True


def init_db():
    db = get_db()
    if isinstance(db, ConexaoPG):
        # vários workers sobem juntos: um de cada vez cria/migra o banco
        db.execute("SELECT pg_advisory_xact_lock(4242)")
    db.executescript(SCHEMA)
    migrar(db)
    if isinstance(db, ConexaoPG) and copiar_do_sqlite(db, current_app.config.get("DATABASE")):
        current_app.logger.warning("Dados do SQLite copiados para o Postgres.")
    origem = current_app.config.get("COPIAR_DO_POSTGRES_URL")
    if not isinstance(db, ConexaoPG) and origem and copiar_do_postgres(db, origem):
        current_app.logger.warning("Dados do Postgres copiados para o SQLite.")
    if not isinstance(db, ConexaoPG):
        volume = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
        caminho = os.path.abspath(current_app.config["DATABASE"])
        if volume and not caminho.startswith(os.path.abspath(volume) + os.sep):
            current_app.logger.error("SQLite FORA do volume (%s): os dados somem a cada deploy!", caminho)
        elif volume:
            current_app.logger.warning("Banco: SQLite em %s (no volume).", caminho)
    marca = current_app.config.get("LIMPAR_DADOS_DE_TESTE")
    if marca:
        from . import limpeza
        db.execute("CREATE TABLE IF NOT EXISTS ppz_meta (chave TEXT PRIMARY KEY, valor TEXT)")
        apagados = limpeza.limpar(db, marca)
        if apagados is not None:
            current_app.logger.warning("Limpeza dos dados de teste feita: %s",
                                       {k: v for k, v in apagados.items() if v})
            current_app.config["LIMPEZA_FEITA_AGORA"] = True
            from . import armazenamento
            b = armazenamento.bucket()
            if b is not None:
                try:
                    fotos = sum(b.apagar_prefixo(p) for p in ("posts/", "mural/"))
                    current_app.logger.warning("Limpeza: %s fotos de teste apagadas do bucket.", fotos)
                except Exception as erro:  # noqa: BLE001 - o banco já está limpo; fotos soltas não aparecem
                    current_app.logger.warning("Limpeza: não deu pra apagar as fotos do bucket: %s", erro)
    # visitantes não ficam mais no banco: apaga as linhas de visitante que sobraram de antes
    # (conta apagada fica, por causa dos pagamentos; só sai quem nunca entrou)
    visitantes = """SELECT id FROM usuarios u WHERE NOT EXISTS (SELECT 1 FROM identidades i WHERE i.user_id = u.id)
                    AND NOT EXISTS (SELECT 1 FROM pagamentos p WHERE p.user_id = u.id) AND u.nome <> 'Conta apagada'"""
    try:
        for tabela in ("presencas", "correios", "votos", "interesses", "curtidas", "missoes_feitas"):
            db.execute(f"DELETE FROM {tabela} WHERE user_id IN ({visitantes})")
        saiu = db.execute(f"DELETE FROM usuarios WHERE id IN ({visitantes})").rowcount
        db.commit()
        if saiu:
            current_app.logger.warning("Visitantes antigos apagados do banco: %s", saiu)
    except Exception as erro:  # noqa: BLE001 - visitante com algum dado inesperado: fica, e o app sobe igual
        db.rollback()
        current_app.logger.warning("Não deu pra apagar os visitantes antigos: %s", erro)
    # renomeações de turmas iniciais em bancos que já existem
    db.execute("""UPDATE grupos SET nome = 'Turistando no PP',
                  descricao = 'Primeira vez no São João de Campina? Chega junto e bora conhecer tudo!'
                  WHERE nome = 'Turistas de Recife' AND criador IS NULL""")
    nome, descricao, _, patrocinado, aprovacao = data.GRUPO_DAS_QUADRILHAS
    db.execute(
        """UPDATE grupos SET nome = ?, descricao = ?, patrocinado = ?, aprovacao = ?
           WHERE nome = 'Rota gastronômica' AND descricao = 'Conhecendo as comidas típicas'
             AND criador IS NULL AND patrocinado = 1""",
        (nome, descricao, patrocinado, aprovacao),
    )
    db.execute(
        """UPDATE grupos SET aprovacao = ? WHERE nome = ? AND descricao = ?
           AND criador IS NULL AND criado_em IS NULL AND aprovacao = 0""",
        (aprovacao, nome, descricao),
    )
    db.execute(
        """UPDATE grupos SET base_participantes = ?
           WHERE nome = 'Solteiros no PP' AND criador IS NULL AND criado_em IS NULL AND base_participantes = 38""",
        (data.EXEMPLO_SOLTEIROS,),
    )
    if db.execute("SELECT COUNT(*) FROM grupos").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO grupos (nome, descricao, base_participantes, patrocinado, aprovacao) VALUES (?, ?, ?, ?, ?)",
            data.GRUPOS_INICIAIS,
        )
    db.execute(
        """INSERT INTO grupos (nome, descricao, base_participantes, quando, onde)
           SELECT ?, ?, ?, ?, ? WHERE NOT EXISTS (
               SELECT 1 FROM grupos WHERE nome = ? AND criador IS NULL AND criado_em IS NULL
           )""",
        (*data.GRUPO_FEIRA_DA_PRATA, data.GRUPO_FEIRA_DA_PRATA[0]),
    )
    db.commit()
