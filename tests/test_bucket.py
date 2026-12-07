"""Fotos no bucket: guarda, entrega por link assinado, migra as antigas e apaga junto com o post."""
from io import BytesIO

from PIL import Image
import pytest

from app import create_app
from app.armazenamento import BucketNaMemoria
from tests.banco import executar
from tests.test_cartas import pessoa
from tests.test_espaco_turma import csrf
from tests.test_feed import html, ids_posts, publicar_look
from tests.test_turmas_par import criar_turma


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})
    app.extensions["armazenamento"] = BucketNaMemoria()
    return app


def bucket(app):
    return app.extensions["armazenamento"].objetos


def linha(app, sql, params=()):
    from app.db import get_db
    with app.app_context():
        return get_db().execute(sql, params).fetchone()


def test_foto_do_post_vai_pro_bucket_e_sai_por_link(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    publicar_look(ana, "Look no bucket")
    pid = ids_posts(html(ana, "/resenha?filtro=look"))[0]
    assert set(bucket(app)) == {f"posts/{pid}/foto.jpg", f"posts/{pid}/mini.webp"}
    assert bucket(app)[f"posts/{pid}/mini.webp"][1] == "image/webp"
    # o banco fica leve: só guarda onde a foto está
    f = linha(app, "SELECT jpeg, mini, chave FROM look_fotos WHERE post_id = ?", (pid,))
    assert bytes(f["jpeg"]) == b"" and f["mini"] is None and f["chave"] == f"posts/{pid}"
    # o app confere quem pode ver e manda pro link do bucket
    r = ana.get(f"/resenha/post/{pid}/foto?tam=mini")
    assert r.status_code == 302 and r.location.startswith(f"https://bucket.teste/posts/{pid}/mini.webp")
    assert ana.get(f"/resenha/post/{pid}/foto").location.startswith(f"https://bucket.teste/posts/{pid}/foto.jpg")
    # apagar o post apaga a foto do bucket
    ana.post(f"/resenha/post/{pid}/apagar")
    assert not bucket(app)


def test_foto_antiga_do_banco_migra_na_primeira_vez(app):
    app.extensions["armazenamento"] = None  # como era antes do bucket
    ana = pessoa(app, "Ana", "ana@e.com")
    publicar_look(ana)
    pid = ids_posts(html(ana, "/resenha?filtro=look"))[0]
    assert linha(app, "SELECT chave FROM look_fotos WHERE post_id = ?", (pid,))["chave"] is None
    app.extensions["armazenamento"] = BucketNaMemoria()  # liga o bucket
    executar(app, "UPDATE look_fotos SET mini = NULL WHERE post_id = ?", (pid,))  # bem antiga: nem miniatura
    assert ana.get(f"/resenha/post/{pid}/foto?tam=mini").status_code == 302
    assert set(bucket(app)) == {f"posts/{pid}/foto.jpg", f"posts/{pid}/mini.webp"}
    assert bytes(linha(app, "SELECT jpeg FROM look_fotos WHERE post_id = ?", (pid,))["jpeg"]) == b""


def test_bucket_fora_do_ar_nao_perde_a_foto(app):
    app.extensions["armazenamento"] = BucketNaMemoria(falhar=True)
    ana = pessoa(app, "Ana", "ana@e.com")
    publicar_look(ana)
    pid = ids_posts(html(ana, "/resenha?filtro=look"))[0]
    r = ana.get(f"/resenha/post/{pid}/foto")
    assert r.status_code == 200 and r.mimetype == "image/jpeg" and Image.open(BytesIO(r.data)).size == (50, 80)


def test_mural_e_apagar_conta_tiram_as_fotos_do_bucket(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    base = f"/bora-junto/{criar_turma(ana)}"
    bia.post(base + "/entrar")
    mural = base + "?aba=mural"
    foto = BytesIO()
    Image.new("RGB", (40, 50), "purple").save(foto, format="PNG")
    foto.seek(0)
    bia.post(base + "/mural", data={"csrf": csrf(bia, mural), "texto": "Quadrilha", "foto": (foto, "q.png")})
    pub = linha(app, "SELECT id, foto, foto_chave FROM grupo_publicacoes")
    assert pub["foto"] is None and pub["foto_chave"] == f"mural/{pub['id']}/foto.jpg"
    assert 'class="foto-look"' in html(ana, mural)  # continua aparecendo como foto
    assert ana.get(f"{base}/mural/{pub['id']}/foto").location.startswith("https://bucket.teste/mural/")
    # a Bia também posta na Resenha e depois apaga a conta: tudo dela sai do bucket
    publicar_look(bia)
    assert len(bucket(app)) == 3
    bia.post("/perfil/apagar", data={"confirmo": "APAGAR"})
    assert not bucket(app)
