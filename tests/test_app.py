import pytest

from app import core, create_app, data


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


def test_recompensas_respeitam_total():
    r = core.recompensas(10, 12)
    assert [x["marco"] for x in r] == ["5/12", "10/12", "12/12"]
    assert [x["liberada"] for x in r] == [True, True, False]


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
                                 "/passaporte", "/resenha", "/guia", "/guia?orcamento=150", "/status", "/explorar",
                                 "/meu-sao-joao/cartao.svg", "/saude"])
def test_paginas_abrem(client, url):
    assert client.get(url).status_code == 200


def test_contador_marca_e_desmarca(client):
    client.post("/meu-sao-joao/dia/3")
    client.post("/meu-sao-joao/dia/4")
    assert "<strong>2</strong><span>/30</span>" in client.get("/meu-sao-joao").get_data(as_text=True)
    client.post("/meu-sao-joao/dia/3")
    assert "<strong>1</strong><span>/30</span>" in client.get("/meu-sao-joao").get_data(as_text=True)
    assert client.post("/meu-sao-joao/dia/31").status_code == 400


def test_config_reduz_total_e_apaga_dias_fora(client):
    client.post("/meu-sao-joao/dia/10")
    client.post("/meu-sao-joao/config", data={"nome": "Lucas", "total_dias": "5"})
    html = client.get("/meu-sao-joao").get_data(as_text=True)
    assert "<strong>0</strong><span>/5</span>" in html
    assert "Lucas" in client.get("/meu-sao-joao/cartao.svg").get_data(as_text=True)


def test_cartao_escapa_nome(client):
    client.post("/meu-sao-joao/config", data={"nome": "<script>x", "total_dias": "30"})
    svg = client.get("/meu-sao-joao/cartao.svg").get_data(as_text=True)
    assert "<script>" not in svg and "&lt;script&gt;" in svg


def test_correio_de_exemplo_e_perfis_ficticios(client):
    client.get("/")
    pagina = client.get("/correio").get_data(as_text=True)
    # o exemplo de boas-vindas não vende o Passe nem conta no sino
    assert "Exemplo • assim chega um correio elegante" in pagina and "Ver quem foi" not in pagina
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


def test_correio_de_outro_usuario_nao_pode_ser_respondido(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})
    a, b = app.test_client(), app.test_client()
    a.get("/")
    b.get("/")
    assert b.post("/correio/1/responder", data={"acao": "recusar"}).status_code == 404


def test_grupos_entrar_sair_criar(client):
    comprar_passe(client)
    html = client.get("/bora-junto").get_data(as_text=True)
    assert "Turistando no PP" in html and "Seja o primeiro" in html
    r = client.post("/bora-junto/1/entrar")
    assert r.headers["Location"].endswith("/bora-junto/1")
    assert "1 pessoa" in client.get("/bora-junto").get_data(as_text=True)
    client.post("/bora-junto/1/entrar")  # de novo = sair
    assert "Tu tá dentro" not in client.get("/bora-junto").get_data(as_text=True)
    r = client.post("/bora-junto/criar", data={"nome": "Turma de Natal", "quando": "Sábado 21h"}, follow_redirects=True)
    assert "Turma de Natal" in r.get_data(as_text=True) and "Sábado 21h" in r.get_data(as_text=True)


def test_meu_par_mostra_compativeis(client):
    client.post("/meu-par/interesses", data={"interesse": ["Encontrar um xodó", "invalido"]})
    html = client.get("/meu-par").get_data(as_text=True)
    assert "demonstração" in html and "Perfil de exemplo" in html and "na tua roda agora" in html


def test_passaporte_pontos(client):
    client.post("/passaporte/comida")
    client.post("/passaporte/desafio")
    html = client.get("/passaporte").get_data(as_text=True)
    assert "<strong>300</strong>" in html
    assert client.post("/passaporte/nao-existe").status_code == 404


def test_votar_e_curtir(client):
    from datetime import date
    hoje = f"pp-hoje-{date.today().isoformat()}"
    r = client.post(f"/resenha/enquete/{hoje}/votar", data={"opcao": "0"}, follow_redirects=True)
    assert 'radio-opcao marcada' in r.get_data(as_text=True)  # volta pra home com o voto marcado
    assert client.post("/resenha/enquete/tipo-forrozeiro/votar", data={"opcao": "9"}).status_code == 400
    assert client.post("/resenha/enquete/xyz/votar", data={"opcao": "0"}).status_code == 404
    # a Resenha não mostra mais enquetes nem memes oficiais
    pagina = client.get("/resenha").get_data(as_text=True)
    assert "Do Tu vai?" not in pagina and "Qual é o teu tipo de forrozeiro?" not in pagina


def test_voltar_nao_redireciona_para_fora(client):
    r = client.post("/resenha/enquete/tipo-forrozeiro/votar", data={"opcao": "1", "voltar": "//evil.com"})
    assert r.headers["Location"].endswith("/")
