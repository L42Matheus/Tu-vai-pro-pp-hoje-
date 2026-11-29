import pytest

from app import create_app
from tests.test_cartas import pessoa
from tests.test_enquetes import agendar_presenca


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def html(c, url="/"):
    return c.get(url).get_data(as_text=True)


def test_home_tem_as_secoes_do_mockup(app):
    c = app.test_client()
    pagina = html(c)
    for trecho in ["Meu São João", "Marcar presença", "Compartilhar", "Resenha do PP",
                   "Qual é a boa?", "Programação",
                   "Benefícios perto de ti", "Aféto Confeitaria", "parceiros/asa.jpg", "Campina Grande •",
                   "PPzeiros", "PPzeiro(a)!", "Toda casa tem", "api.whatsapp.com/send?phone=5583994092092", "https://asanet.com.br/asa/"]:
        assert trecho in pagina, trecho
    assert 'id="enquete-inicio"' not in pagina
    # abas novas
    for aba in ["Início", "Resenha", "Conexões", "Explorar", "Perfil"]:
        assert f"</span>{aba}" in pagina, aba


def test_quem_vai_hoje_mostra_reais_so_pra_quem_tem_passe(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    sem = pessoa(app, "Sem", "sem@e.com", passe=False)
    eid = agendar_presenca(app)
    bia.post(f"/resenha/enquete/{eid}/votar", data={"opcao": "0", "versao": "1"})
    secao = lambda c: html(c).split("Check-in da noite")[1].split("</section>")[0]
    assert "Bia" in secao(ana) and "1 PPzeiro confirmou" in secao(ana)
    # sem Passe: vê só a contagem, nunca quem é
    assert "Bia" not in secao(sem) and "1 PPzeiro confirmou" in secao(sem)
    # quem disse que não vai não aparece
    bia.post(f"/resenha/enquete/{eid}/votar", data={"opcao": "2", "versao": "1"})
    assert "Bia" not in secao(ana) and "Ninguém confirmou ainda" in secao(ana)
    bia.post(f"/resenha/enquete/{eid}/votar", data={"opcao": "1", "versao": "1"})
    assert "1 voto" in secao(ana) and "Ninguém confirmou ainda" in secao(ana)


def test_conexoes_e_programacao(app):
    c = app.test_client()
    assert "Correio elegante" in html(c, "/conexoes") and "Entra pra conhecer a galera" in html(c, "/conexoes")
    assert "a confirmar" in html(c, "/programacao")
    ana = pessoa(app, "Ana", "ana@e.com")
    ana.post("/bora-junto/criar", data={"nome": "Turma X", "quando": "Sábado, 21h", "onde": "Pirâmide do PP"})
    com_turma = html(ana, "/conexoes")
    assert "Minhas turmas" in com_turma and "Turma X" in com_turma and "Pirâmide do PP" in com_turma
    assert "Explorar turmas" in com_turma and 'href="/bora-junto#criar"' in com_turma
    assert 'id="criar"' in html(c, "/bora-junto")


def test_feed_da_resenha_na_home(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    assert "Escrever na Resenha" in html(app.test_client())
    for n in range(3):
        ana.post("/resenha/postar", data={"tipo": "agora", "texto": f"Show lotado parte {n}"})
    ana.post("/resenha/postar", data={"tipo": "resenha", "texto": "isso não é agora"})
    com = html(ana)
    sem = html(app.test_client())
    for pagina in (com, sem):
        # 4 posts só de texto: empilhados de dois em dois
        assert "Resenha do PP" in pagina and pagina.count('class="cartao-agora"') == 4
        assert pagina.count('class="resenha-espaco resenha-dupla"') == 2
        assert "isso não é agora" in pagina and "Show lotado parte 2" in pagina


def test_plural_de_quem_vai(app):
    eid = agendar_presenca(app)
    for i in range(2):
        c = pessoa(app, f"P{i}", f"p{i}@e.com")
        c.post(f"/resenha/enquete/{eid}/votar", data={"opcao": "0", "versao": "1"})
    assert "2 PPzeiros confirmaram" in html(app.test_client())


def test_conexoes_mostra_objetivos_sem_turma_pra_resenha(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")  # ativou com dançar + amizade
    pagina = html(ana, "/conexoes")
    assert "Par pra dançar" in pagina and "Amizade" in pagina and "Um xodó" in pagina
    assert "Turma pra resenha" not in pagina and "Turma pra resenha" not in html(ana, "/meu-par")
    assert "1 pessoa" in pagina and "1 pra conhecer" in pagina
    assert "Nenhuma conversa ainda" in pagina and "Encontrar uma turma" in pagina
    sem_par = pessoa(app, "Sem", "sem@e.com", ativar_par=False)
    assert "Aparece pra galera" in html(sem_par, "/conexoes")


def test_post_curto_sozinho_faz_dupla_com_o_proximo_curto():
    from app.routes import _empilhar_pequenos
    texto = lambda i: {"id": i, "tem_foto": False}
    foto = lambda i: {"id": i, "tem_foto": True}
    espacos = _empilhar_pequenos([texto(1), texto(2), texto(3), foto(4), texto(5)])
    assert [[p["id"] for p in e["posts"]] for e in espacos] == [[1, 2], [3, 5], [4]]
