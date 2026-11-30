import pytest

from app import create_app


@pytest.fixture
def client(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"}).test_client()


def test_tela_de_apresentacao(client):
    pagina = client.get("/bem-vindo").get_data(as_text=True)
    for trecho in ["aPPZeiros", "Tu vai pro PP hoje?", "Conta teus dias no PP", "Correio elegante e Meu par",
                   "Bora junto?", "Resenha do PP", "Criar conta ou entrar", "Explorar primeiro", "ppz_apresentado"]:
        assert trecho in pagina, trecho
    # sem topo nem abas
    assert 'class="appbar"' not in pagina and 'class="menu"' not in pagina


def test_home_manda_visitante_novo_pra_apresentacao(client):
    pagina = client.get("/").get_data(as_text=True)
    assert "localStorage.getItem('ppz_apresentado')" in pagina and '"/bem-vindo"' in pagina
    client.post("/entrar/demo", data={"nome": "Lu", "email": "lu@e.com"})
    assert "ppz_apresentado" not in client.get("/").get_data(as_text=True)  # logado não vê de novo
