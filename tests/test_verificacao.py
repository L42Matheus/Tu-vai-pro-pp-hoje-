"""Verificação do Meu par: selfie com gesto, aprovada pela moderação."""
from io import BytesIO

import pytest
from PIL import Image

from app import create_app
from app.db import get_db

pytestmark = pytest.mark.verificacao_real


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                       "MODERACAO_CHAVE": "chave"})


def jpeg():
    saida = BytesIO()
    Image.new("RGB", (60, 80), (200, 120, 90)).save(saida, format="JPEG")
    return saida.getvalue()


def pessoa(app, nome, email):
    c = app.test_client()
    c.post("/entrar/demo", data={"nome": nome, "email": email})
    c.post("/perfil", data={"nome": nome, "nascimento": "1996-06-24", "cidade": "Recife – PE"})
    r = c.post("/passe/comprar", data={"aceite": "sim"})
    c.post(r.headers["Location"] + "/simular")
    with c.session_transaction() as s:
        c.uid = s["uid"]
    return c


def csrf(c):
    c.get("/meu-par/verificar")
    with c.session_transaction() as s:
        return s["csrf_conta"]


def foto_perfil(c):
    c.post("/perfil/foto", data={"foto": (BytesIO(jpeg()), "eu.jpg")}, content_type="multipart/form-data")


def mandar_selfie(c):
    return c.post("/meu-par/verificar", data={"csrf": csrf(c), "aceite": "sim", "selfie": (BytesIO(jpeg()), "s.jpg")},
                  content_type="multipart/form-data")


def moderador(app):
    m = pessoa(app, "Mod", "mod@e.com")
    m.post("/moderacao/entrar", data={"chave": "chave"})
    with m.session_transaction() as s:
        m.token = s.get("csrf_conta") or ""
    if not m.token:
        m.get("/moderacao")
        with m.session_transaction() as s:
            m.token = s["csrf_conta"]
    return m


def vid(app, uid):
    with app.app_context():
        return get_db().execute("SELECT id FROM verificacoes WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchone()[0]


def test_sem_verificacao_nao_ativa_nem_aparece(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    r = ana.post("/meu-par/ativar", data={"objetivo": "danca", "aceite": "sim"})
    assert r.headers["Location"].endswith("/meu-par/verificar")
    pagina = ana.get("/meu-par").get_data(as_text=True)
    assert "Antes, mostra que é tu" in pagina and "Colocar foto no perfil" in pagina


def test_fluxo_completo_selfie_aprovada(app):
    ana, bia = pessoa(app, "Ana", "ana@e.com"), pessoa(app, "Bia", "bia@e.com")
    foto_perfil(ana)
    assert "Faz este gesto" in ana.get("/meu-par/verificar").get_data(as_text=True)
    mandar_selfie(ana)
    assert "Tua selfie tá em análise" in ana.get("/meu-par").get_data(as_text=True)
    m = moderador(app)
    painel = m.get("/moderacao").get_data(as_text=True)
    assert "Selfie com o gesto" in painel
    v = vid(app, ana.uid)
    assert m.get(f"/moderacao/verificacao/{v}/selfie").status_code == 200
    assert ana.get(f"/moderacao/verificacao/{v}/selfie").status_code == 404  # só moderador vê
    m.post(f"/moderacao/verificacao/{v}/aprovar", data={"csrf": m.token})
    with app.app_context():
        assert get_db().execute("SELECT selfie FROM verificacoes WHERE id = ?", (v,)).fetchone()[0] is None
    ana.post("/meu-par/ativar", data={"objetivo": "danca", "aceite": "sim"})
    foto_perfil(bia)
    with app.app_context():
        db = get_db()
        db.execute("UPDATE usuarios SET verificado_em = CURRENT_TIMESTAMP, meu_par_ativo = 1 WHERE id = ?", (bia.uid,))
        db.commit()
    assert "Ana, " in bia.get("/meu-par?modo=lista").get_data(as_text=True)
    # trocar a foto desfaz a verificação e tira do Meu par
    foto_perfil(ana)
    assert "Ana, " not in bia.get("/meu-par?modo=lista").get_data(as_text=True)


def test_selfie_recusada_mostra_motivo(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    foto_perfil(ana)
    mandar_selfie(ana)
    m = moderador(app)
    m.post(f"/moderacao/verificacao/{vid(app, ana.uid)}/recusar", data={"csrf": m.token, "motivo": "gesto"})
    pagina = ana.get("/meu-par").get_data(as_text=True)
    assert "não é o que o app pediu" in pagina and "Tentar de novo" in pagina


def test_sair_da_conta_vai_pro_bem_vindo(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    assert ana.post("/sair").headers["Location"].endswith("/bem-vindo")
