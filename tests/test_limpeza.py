"""Limpeza única dos dados de teste antes do lançamento."""
from app import create_app
from app.db import get_db
from tests.test_bucket import publicar_look
from tests.test_cartas import pessoa
from tests.test_lojista import criar_barraca, item, lojista
from tests.test_turmas_par import criar_turma


def contar(app, sql):
    with app.app_context():
        return get_db().execute(sql).fetchone()[0]


def test_limpeza_apaga_dados_de_teste_uma_vez_e_mantem_o_do_app(tmp_path):
    cfg = {"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"}
    app = create_app(cfg)
    turmas_iniciais = contar(app, "SELECT COUNT(*) FROM grupos")
    ana = pessoa(app, "Ana", "ana@e.com")
    publicar_look(ana)
    criar_turma(ana)
    loja = lojista(app)
    item(loja, criar_barraca(loja), "Pamonha")
    assert contar(app, "SELECT COUNT(*) FROM grupos") == turmas_iniciais + 1
    assert contar(app, "SELECT COUNT(*) FROM pagamentos") and contar(app, "SELECT COUNT(*) FROM barracas")

    limpo = create_app({**cfg, "LIMPAR_DADOS_DE_TESTE": "pre-lancamento"})
    assert limpo.config.get("LIMPEZA_FEITA_AGORA")
    for tabela in ["usuarios", "identidades", "posts", "look_fotos", "pagamentos", "barracas", "lojistas",
                   "grupo_membros", "presencas"]:
        assert contar(limpo, f"SELECT COUNT(*) FROM {tabela}") == 0, tabela
    assert contar(limpo, "SELECT COUNT(*) FROM grupos") == turmas_iniciais  # as turmas do app ficam
    assert limpo.test_client().get("/").status_code == 200

    # com a mesma marca não roda de novo: conta criada depois continua lá
    pessoa(limpo, "Bia", "bia@e.com", passe=False)
    de_novo = create_app({**cfg, "LIMPAR_DADOS_DE_TESTE": "pre-lancamento"})
    assert not de_novo.config.get("LIMPEZA_FEITA_AGORA")
    assert contar(de_novo, "SELECT COUNT(*) FROM identidades") == 1
