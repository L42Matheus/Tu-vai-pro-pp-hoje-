"""Limpeza única dos dados de teste, antes do lançamento.

Roda quando o app sobe com LIMPAR_DADOS_DE_TESTE preenchida, e só uma vez por valor
(fica anotado em ppz_meta). Apaga contas, posts, turmas criadas pela galera, lojas,
pagamentos simulados e fotos do bucket. Mantém o que é do app: turmas iniciais,
programação dos shows (enquetes), pontos oficiais do mapa e as configurações.
"""
from __future__ import annotations

# filhas antes das mães (no SQLite as chaves estrangeiras não apagam em cascata sozinhas)
TABELAS = [
    "post_curtidas", "post_comentarios", "conteudo_denuncias", "look_fotos", "posts",
    "grupo_votos", "grupo_reacoes", "grupo_publicacoes", "grupo_leituras", "grupo_mensagens", "grupo_temas",
    "grupo_pedidos", "grupo_removidos", "grupo_membros",
    "par_interesses", "par_dispensados", "cartas", "mensagens", "bloqueios", "denuncias",
    "pedidos_correio", "pagamentos", "correios",
    "presencas", "interesses", "missoes_feitas", "votos", "curtidas",
    "city_denuncias", "city_previas", "lojas",
    "barraca_pagamentos", "barraca_itens", "barracas", "lojistas",
    "identidades", "contas_email", "banidos", "contatos", "moderacao_log", "tentativas_auth",
]


def limpar(db, marca: str) -> dict | None:
    """Devolve quantas linhas saíram de cada tabela, ou None se essa limpeza já rodou."""
    chave = f"limpeza:{marca}"
    if db.execute("SELECT 1 FROM ppz_meta WHERE chave = ?", (chave,)).fetchone():
        return None
    apagados = {}
    for tabela in TABELAS:
        apagados[tabela] = db.execute(f"DELETE FROM {tabela}").rowcount
    apagados["city_pontos (da galera)"] = db.execute("DELETE FROM city_pontos WHERE origem <> 'moderacao'").rowcount
    apagados["grupos (criados pela galera)"] = db.execute(
        "DELETE FROM grupos WHERE criador IS NOT NULL OR criado_em IS NOT NULL").rowcount
    apagados["usuarios"] = db.execute("DELETE FROM usuarios").rowcount
    db.execute("INSERT INTO ppz_meta (chave, valor) VALUES (?, ?)", (chave, "feito"))
    db.commit()
    return apagados
