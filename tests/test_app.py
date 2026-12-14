import pytest

from app import core, create_app, data
from app.db import get_db


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})
    return app.test_client()


def entrar(client, email="teste@exemplo.com", nome="Teste", nascimento="1995-06-24"):
    client.post("/entrar/demo", data={"nome": nome, "email": email})
    if nascimento:
        client.post("/perfil", data={"nome": nome, "nascimento": nascimento})


def comprar_passe(client):
    """Entra (modo demonstração), compra o Passe e aprova o Pix simulado."""
    entrar(client)
    r = client.post("/passe/comprar", data={"aceite": "sim"})
    assert r.status_code == 302 and "/passe/pagamento/" in r.headers["Location"]
    pag_id = int(r.headers["Location"].rstrip("/").split("/")[-1])
    client.post(f"/passe/pagamento/{pag_id}/simular")
    return pag_id


# ---------------------------------------------------------------- regras
def test_titulos():
    assert core.titulo(0, 30) is None
    assert core.titulo(1, 30) == "Estreante do PP"
    assert core.titulo(10, 30) == "Forrozeiro oficial"
    assert core.titulo(29, 30) == "Só falta morar no PP"
    assert core.titulo(30, 30) == "Lenda do PP"
    assert core.titulo(3, 3) == "Lenda do PP"


def test_proxima_conquista():
    assert core.proxima_conquista(0, 30) == {"nome": "Estreante do PP", "faltam": 1}
    assert core.proxima_conquista(26, 30) == {"nome": "Lenda do PP", "faltam": 4}
    assert core.proxima_conquista(30, 30) is None


def test_compatibilidade():
    assert core.compatibilidade([], ["a"]) == 0
    assert core.compatibilidade(["a", "b"], ["b", "c"]) == 50


def test_roteiro_cabe_no_orcamento_e_prioriza_pp():
    r = core.montar_roteiro(150, [], data.SLOTS_GUIA)
    assert r["usado"] + r["saldo"] == 150
    assert sum(i["custo"] for i in r["itens"]) == r["usado"] <= 150
    assert any(i["titulo"] == "Parque do Povo" for i in r["itens"])
    so_pp = core.montar_roteiro(35, ["gastronomia"], data.SLOTS_GUIA)
    assert [i["titulo"] for i in so_pp["itens"] if i["custo"]] == ["Parque do Povo"]
    horas = [i["hora"] for i in r["itens"]]
    assert horas == sorted(horas)


def test_roteiro_respeita_horario_inicial():
    r = core.montar_roteiro(500, [], data.SLOTS_GUIA, inicio=17.5)
    assert min(i["hora"] for i in r["itens"]) >= 17.5


# ---------------------------------------------------------------- telas
@pytest.mark.parametrize("url", ["/", "/meu-sao-joao", "/correio", "/bora-junto", "/meu-par",
                                 "/resenha", "/status", "/explorar",
                                 "/meu-sao-joao/cartao.svg", "/saude"])
def test_paginas_abrem(client, url):
    assert client.get(url).status_code == 200


def test_contador_marca_e_desmarca(client):
    # visitante só olha: marcar uma noite pede a conta e volta pro calendário depois
    r = client.post("/meu-sao-joao/dia/3", headers={"Referer": "http://localhost/meu-sao-joao"})
    assert r.location.startswith("/entrar?proximo=/meu-sao-joao")
    entrar(client)
    client.post("/meu-sao-joao/dia/3")
    client.post("/meu-sao-joao/dia/4")
    assert "<strong>2</strong><span>/30</span>" in client.get("/meu-sao-joao").get_data(as_text=True)
    client.post("/meu-sao-joao/dia/3")
    assert "<strong>1</strong><span>/30</span>" in client.get("/meu-sao-joao").get_data(as_text=True)
    assert client.post("/meu-sao-joao/dia/31").status_code == 400


def test_config_reduz_total_e_apaga_dias_fora(client):
    entrar(client)
    client.post("/meu-sao-joao/dia/10")
    client.post("/meu-sao-joao/config", data={"nome": "Lucas", "total_dias": "5"})
    html = client.get("/meu-sao-joao").get_data(as_text=True)
    assert "<strong>0</strong><span>/5</span>" in html
    assert "Lucas" in client.get("/meu-sao-joao/cartao.svg").get_data(as_text=True)


def test_cartao_escapa_nome(client):
    entrar(client)
    client.post("/meu-sao-joao/config", data={"nome": "<script>x", "total_dias": "30"})
    svg = client.get("/meu-sao-joao/cartao.svg").get_data(as_text=True)
    assert "<script>" not in svg and "&lt;script&gt;" in svg


def test_correio_de_exemplo_e_perfis_ficticios(client):
    entrar(client)  # o correio de exemplo chega quando a conta é criada
    client.get("/")  # consome os avisos do login
    pagina = client.get("/correio").get_data(as_text=True)
    # o exemplo de boas-vindas não vende o Passe nem conta no sino
    assert "Exemplo • assim chega um correio elegante" in pagina and "Ver quem foi" not in pagina
    assert all(f'/static/perfis-correio/{perfil["id"]}.webp' in pagina for perfil in data.PERFIS)
    assert "demonstração" not in pagina
    assert '<b class="badge">' not in client.get("/").get_data(as_text=True)
    comprar_passe(client)
    # perfis fictícios não recebem correio, nem com Passe
    r = client.post("/correio/enviar", data={"destino": "d:1", "mensagem": "Oi"}, follow_redirects=True)
    assert "não recebem correio" in r.get_data(as_text=True)
    assert 'value="d:' not in client.get("/correio").get_data(as_text=True)
    # o exemplo não pode ser "retribuído", só dispensado
    assert client.post("/correio/1/responder", data={"acao": "retribuir"}).status_code == 400
    r = client.post("/correio/1/responder", data={"acao": "entendi"}, follow_redirects=True)
    assert "Quando alguém de verdade" in r.get_data(as_text=True)
    assert client.post("/correio/1/responder", data={"acao": "entendi"}).status_code == 404


def test_correio_publico_convida_visitante_sem_exibir_perfis_ficticios(client):
    client.application.config["TESTING"] = False

    pagina = client.get("/correio").get_data(as_text=True)
    assert "Entrar ou criar conta" in pagina
    assert "/static/perfis-correio/" not in pagina
    assert "Mariana, 26" not in pagina


def test_correio_de_outro_usuario_nao_pode_ser_respondido(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})
    a, b = app.test_client(), app.test_client()
    entrar(a, email="a@e.com")
    entrar(b, email="b@e.com")
    assert b.post("/correio/1/responder", data={"acao": "recusar"}).status_code == 404


def test_grupos_entrar_sair_criar(client):
    comprar_passe(client)
    r = client.post("/bora-junto/criar", data={"nome": "Turma de Natal", "quando": "Sábado 21h", "acesso": "aberta"})
    caminho_turma = r.headers["Location"]
    participante = client.application.test_client()
    entrar(participante, email="participante@exemplo.com", nascimento=None)
    assert "Turma de Natal" in participante.get("/bora-junto").get_data(as_text=True)
    pagina = participante.get(caminho_turma).get_data(as_text=True)
    assert "Sábado 21h" in pagina
    assert "Ativa teu Passe do PP pra participar" in pagina
    assert participante.post(f"{caminho_turma}/entrar").headers["Location"].endswith("/passe")

    # O segundo cliente compra seu próprio Passe.
    pagamento = participante.post("/passe/comprar", data={"aceite": "sim"}).headers["Location"]
    participante.post(f"{pagamento}/simular")
    pagina = participante.get(caminho_turma).get_data(as_text=True)
    assert "Confirma tua data de nascimento" in pagina
    assert "Ativa teu Passe do PP pra participar" not in pagina

    participante.post("/perfil", data={"nome": "Participante", "nascimento": "1995-06-24"})
    assert "Entrar na turma</button>" in participante.get(caminho_turma).get_data(as_text=True)
    assert participante.post(f"{caminho_turma}/entrar").headers["Location"].endswith(caminho_turma)
    assert "Tu tá dentro" in participante.get("/bora-junto").get_data(as_text=True)
    participante.post(f"{caminho_turma}/entrar")  # de novo = sair
    assert "Tu tá dentro" not in participante.get("/bora-junto").get_data(as_text=True)


def test_turmas_de_exemplo_so_aparecem_para_visitantes(client):
    lista = client.get("/bora-junto").get_data(as_text=True)
    assert "Solteiros no PP" in lista and "Partiu Feira da Prata" in lista
    assert "Turistando no PP" in lista and "Turma das quadrilhas" in lista
    assert "35 pessoas" in lista and "400 pessoas" in lista
    assert client.get("/bora-junto/3").status_code == 200

    entrar(client)
    lista = client.get("/bora-junto").get_data(as_text=True)
    assert "Ainda não tem turma por aqui" in lista
    assert "Entra e cria turmas com o Passe do PP" in lista
    assert "Solteiros no PP" not in lista and "Partiu Feira da Prata" not in lista
    assert "Cria tua turma" in client.get("/").get_data(as_text=True)
    exemplo = client.get("/bora-junto/3", follow_redirects=True)
    assert exemplo.request.path == "/bora-junto"
    assert exemplo.history[0].status_code == 302
    assert "Solteiros no PP" not in exemplo.get_data(as_text=True)

    comprar_passe(client)
    with client.application.app_context():
        db = get_db()
        db.execute("INSERT INTO grupo_membros (grupo_id, user_id) SELECT 3, user_id FROM identidades")
        db.commit()

    assert "Criar uma turma" in client.get("/bora-junto").get_data(as_text=True)
    assert client.post("/bora-junto/3/entrar").status_code == 404
    assert "Solteiros no PP" not in client.get("/conexoes").get_data(as_text=True)
    assert "Solteiros no PP" not in client.get("/perfil").get_data(as_text=True)
    assert client.get("/pp-city/agora.json").get_json()["turmas"] == []


def test_turma_de_exemplo_existente_e_atualizada(tmp_path):
    config = {"TESTING": True, "DATABASE": str(tmp_path / "turmas.sqlite3"), "SECRET_KEY": "t"}
    app = create_app(config)
    with app.app_context():
        db = get_db()
        gid = db.execute("SELECT id FROM grupos WHERE nome = ?", ("Turma das quadrilhas",)).fetchone()[0]
        db.execute(
            """UPDATE grupos SET nome = ?, descricao = ?, patrocinado = 1 WHERE id = ?""",
            ("Rota gastronômica", "Conhecendo as comidas típicas", gid),
        )
        db.execute("DELETE FROM grupos WHERE nome = ?", ("Partiu Feira da Prata",))
        db.execute("UPDATE grupos SET base_participantes = 38 WHERE nome = ?", ("Solteiros no PP",))
        db.commit()

    create_app(config)
    app = create_app(config)
    with app.test_client() as client:
        lista = client.get("/bora-junto").get_data(as_text=True)
        assert "Rota gastronômica" not in lista and "Patrocinado" not in lista
        assert 'href="/cadastro?proximo=/bora-junto"' in lista
        assert lista.count("Partiu Feira da Prata") == 1
        assert "35 pessoas" in lista and "400 pessoas" in lista
        turma = client.get(f"/bora-junto/{gid}").get_data(as_text=True)
        assert "Turma das quadrilhas" in turma and "Com aprovação" in turma


def test_meu_par_mostra_compativeis(client):
    client.post("/meu-par/interesses", data={"interesse": ["Encontrar um xodó", "invalido"]})
    html = client.get("/meu-par").get_data(as_text=True)
    assert "/static/perfis-correio/" in html and "A roda tá se formando!" in html and "0 pessoas" not in html
    assert "demonstração" not in html and "Perfil de exemplo" not in html


def test_meu_par_avanca_retratos_so_no_modo_local(client):
    primeiro = client.get("/meu-par?objetivo=amizade").get_data(as_text=True)
    outro = client.get("/meu-par?objetivo=amizade&amostra=3").get_data(as_text=True)
    assert "/static/perfis-correio/1.webp" in primeiro
    assert "/static/perfis-correio/4.webp" in outro
    assert "objetivo=amizade" in outro and "amostra=4" in outro

    xodo = client.get("/meu-par?objetivo=xodo").get_data(as_text=True)
    assert "Larissa, 24" in xodo and "/static/perfis-correio/3.webp" in xodo
    assert "Rafael, 25" in xodo and "/static/perfis-correio/6.webp" in xodo
    assert 'id="par-demo-3"' in xodo and 'id="par-demo-6"' in xodo
    assert 'href="#par-demo-6"' in xodo and 'href="#par-demo-3"' in xodo

    client.application.config["TESTING"] = False
    # no ar (sem modo demonstração) o visitante também vê os exemplos, sempre marcados como exemplo
    publico = client.get("/meu-par?amostra=3").get_data(as_text=True)
    assert "/static/perfis-correio/" in publico and "Exemplo" in publico


def test_passaporte_e_guia_desativados_sem_promessas(client):
    # link direto volta pro Explorar, onde os dois aparecem como "Indisponível por enquanto"
    for url in ["/passaporte", "/guia", "/guia?orcamento=150"]:
        r = client.get(url)
        assert r.status_code == 302 and r.headers["Location"].endswith("/explorar")
    entrar(client)
    assert client.post("/passaporte/comida").status_code == 404
    # nenhuma promessa de desconto, brinde ou parceiro
    for url in ["/meu-sao-joao", "/passe", "/explorar", "/"]:
        html = client.get(url).get_data(as_text=True).lower()
        for palavra in ["desconto", "brinde", "parceiro patrocinador", "cupom", "pamonha grátis", "passaporte junino e"]:
            assert palavra not in html, (url, palavra)


def test_passaporte_pontos(client):
    entrar(client)
    # o Passaporte fica desligado; quando voltar, os pontos continuam somando
    from app import data
    data.PASSAPORTE_ATIVO = True
    try:
        client.post("/passaporte/comida")
        client.post("/passaporte/desafio")
        html = client.get("/passaporte").get_data(as_text=True)
        assert "<strong>300</strong>" in html
        assert client.post("/passaporte/nao-existe").status_code == 404
    finally:
        data.PASSAPORTE_ATIVO = False


def test_votar_e_curtir(client):
    entrar(client)
    assert client.post("/resenha/enquete/tipo-forrozeiro/votar", data={"opcao": "9"}).status_code == 400
    assert client.post("/resenha/enquete/xyz/votar", data={"opcao": "0"}).status_code == 404
    # a Resenha não mostra mais enquetes nem memes oficiais
    pagina = client.get("/resenha").get_data(as_text=True)
    assert "Do Tu vai?" not in pagina and "Qual é o teu tipo de forrozeiro?" not in pagina


def test_voltar_nao_redireciona_para_fora(client):
    entrar(client)
    r = client.post("/resenha/enquete/tipo-forrozeiro/votar", data={"opcao": "1", "voltar": "//evil.com"})
    assert r.headers["Location"].endswith("/")


def test_privacidade_e_termos(client):
    p = client.get("/privacidade").get_data(as_text=True)
    assert "Política de privacidade" in p and 'id="selfie"' in p and "só no Meu par de forró" in p
    t = client.get("/termos").get_data(as_text=True)
    assert "Termos de uso" in t and "7 dias" in t
    assert "/privacidade" in client.get("/entrar").get_data(as_text=True)
