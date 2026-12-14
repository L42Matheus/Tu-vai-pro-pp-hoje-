import re

import pytest

from app import create_app
from tests.test_cartas import id_carta, mandar, pessoa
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
                   "Campina Grande •",
                   "aPPZeiros", "PPzeiro(a)!"]:
        assert trecho in pagina, trecho
    assert 'id="enquete-inicio"' not in pagina
    assert "Benefícios perto de ti" not in pagina and "Chega mais" in pagina and "/market/afeto" in pagina
    # abas novas
    for aba in ["Início", "Resenha", "Conexões", "Explorar", "Perfil"]:
        assert f"</span>{aba}" in pagina, aba


def test_tem_mais_mostra_so_os_atalhos_de_recursos(app):
    visita = app.test_client()
    conta = pessoa(app, "Ana", "ana@e.com", passe=False)
    for cliente, rota_perfil in [(visita, "/entrar"), (conta, "/perfil")]:
        inicio = html(cliente)
        principais = inicio.split('id="atalhos-inicio"', 1)[1].split("</div>", 1)[0]
        extras = inicio.split('<details class="boa-mais">', 1)[1].split("</details>", 1)[0]
        explorar = html(cliente, "/explorar")
        links_extras = re.findall(r'<a href="([^"]+)"', extras)
        links_principais = set(re.findall(r'<a href="([^"]+)"', principais))
        links_explorar = set(re.findall(r'<a class="atalho" href="([^"]+)"', explorar))
        exclusivos_explorar = {rota_perfil, "/sobre", "/contato"}
        assert exclusivos_explorar <= links_explorar
        assert len(links_extras) == len(set(links_extras)) == 6
        assert set(links_extras) == links_explorar - links_principais - exclusivos_explorar
        assert "Passaporte junino" not in extras and "Bora, guia!" not in extras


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
    visitante = html(c, "/conexoes")
    ordem = ['class="cartao bloqueio conexoes-entrar"', 'id="titulo-meu-par"', 'objetivo-turmas',
             'id="conversas"', 'class="conexoes-servicos"', 'class="conexoes-turmas-acoes"']
    posicoes = [visitante.index(secao) for secao in ordem]
    assert posicoes == sorted(posicoes)
    previa = visitante.split('id="conversas"', 1)[1].split("</section>", 1)[0]
    assert "Exemplos" in previa and previa.count("conversa-exemplo") == 3
    assert "Bora dançar um forró hoje?" in previa and "<a " not in previa
    assert "a confirmar" in html(c, "/programacao")
    ana = pessoa(app, "Ana", "ana@e.com")
    ana.post("/bora-junto/criar", data={"nome": "Turma X", "quando": "Sábado, 21h", "onde": "Pirâmide do PP"})
    com_turma = html(ana, "/conexoes")
    conversas = com_turma.split('id="conversas"', 1)[1].split("</section>", 1)[0]
    assert "Turma X" in conversas and "Pirâmide do PP" in conversas and "?aba=chat" in conversas
    assert "conversa-exemplo" not in conversas
    assert "Encontrar uma turma" in com_turma and 'href="/bora-junto#criar"' in com_turma
    assert "Turma X" not in html(c, "/conexoes")
    assert 'id="criar"' in html(c, "/bora-junto")


def test_conexoes_reune_chat_turma_e_bilhete(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")

    mandar(bia, ana)
    cid = id_carta(ana)
    ana.post(f"/carta/{cid}/responder", data={"acao": "retribuir"})
    bia.post(f"/conversa/{cid}", data={"texto": "Bora pro PP hoje?"})
    mandar(cris, ana)

    for nome in ("Turma antiga", "Turma do PP"):
        ana.post("/bora-junto/criar", data={"nome": nome})

    secao = lambda url: html(ana, url).split('id="conversas"', 1)[1].split("</section>", 1)[0]
    resumo = secao("/conexoes")
    assert f'href="/conversa/{cid}"' in resumo and "Bora pro PP hoje?" in resumo
    assert "Novo bilhete recebido" in resumo and "Cris" not in resumo
    assert "Turma do PP" in resumo and "Turma antiga" not in resumo
    assert 'href="/conexoes?conversas=todas#conversas"' in resumo
    assert "Turma antiga" in secao("/conexoes?conversas=todas")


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
    assert "Quando o interesse for dos dois, a conversa abre aqui." in pagina
    assert "Encontrar uma turma" in pagina
    assert pagina.index("Par pra dançar") < pagina.index('id="conversas"')
    sem_par = pessoa(app, "Sem", "sem@e.com", ativar_par=False)
    assert "Aparece pra galera" in html(sem_par, "/conexoes")


def test_post_curto_sozinho_faz_dupla_com_o_proximo_curto():
    from app.routes import _empilhar_pequenos
    texto = lambda i: {"id": i, "tem_foto": False}
    foto = lambda i: {"id": i, "tem_foto": True}
    espacos = _empilhar_pequenos([texto(1), texto(2), texto(3), foto(4), texto(5)])
    assert [[p["id"] for p in e["posts"]] for e in espacos] == [[1, 2], [3, 5], [4]]
