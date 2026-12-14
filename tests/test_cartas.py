import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})


def pessoa(app, nome, email, nascimento="1996-06-24", passe=True, ativar_par=True):
    """Cria um cliente logado (demo), com idade e, se quiser, com Passe."""
    c = app.test_client()
    c.post("/entrar/demo", data={"nome": nome, "email": email})
    if nascimento:
        c.post("/perfil", data={"nome": nome, "nascimento": nascimento, "cidade": "Recife – PE"})
    if passe:
        r = c.post("/passe/comprar", data={"aceite": "sim"})
        c.post(r.headers["Location"] + "/simular")
        if ativar_par and nascimento:
            c.post("/meu-par/ativar", data={"objetivo": ["danca", "amizade"], "aceite": "sim"})
    with c.session_transaction() as s:
        c.uid = s["uid"]
    return c


def mandar(de, para, texto="Bora dançar?"):
    r = de.post("/correio/enviar", data={"destino": f"u:{para.uid}", "mensagem": texto})
    destino = r.headers["Location"]
    if destino.startswith("/passe/pagamento/"):
        return de.post(destino + "/simular", follow_redirects=True)
    return de.get(destino, follow_redirects=True)


def html(c, url="/correio"):
    return c.get(url).get_data(as_text=True)


def id_carta(c):
    import re
    return int(re.search(r"/carta/(\d+)/responder", html(c)).group(1))


def test_so_aparece_quem_tem_passe_e_18(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    pessoa(app, "SemPasse", "sp@e.com", passe=False)
    pessoa(app, "Menor", "menor@e.com", nascimento="2015-01-01")
    pessoa(app, "SemIdade", "si@e.com", nascimento=None)
    pagina = html(ana)
    assert "Bia, 30" in pagina or "Bia, 29" in pagina
    for nome in ["SemPasse", "Menor", "SemIdade"]:
        assert nome not in pagina
    assert "Ana," not in html(ana).split("Quem vai pro PP")[2]  # não aparece pra si mesma


def test_fluxo_completo_anonimo_match_conversa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    r = mandar(ana, bia, "Contigo eu danço até a quadrilha")
    assert "Correio enviado" in r.get_data(as_text=True)
    # Bia recebe sem saber quem foi
    pagina_bia = html(bia)
    recebido = pagina_bia.split("Chegou um correio elegante!")[1].split("</section>")[0]
    assert "Contigo eu danço" in recebido and "Ana" not in recebido
    # Ana vê aguardando
    assert "Para Ana" not in html(ana) and "Para Bia" in html(ana)
    cid = id_carta(bia)
    r = bia.post(f"/carta/{cid}/responder", data={"acao": "retribuir"})
    assert r.headers["Location"].endswith("/conexoes#conversas")
    assert "Novo match" in html(bia, "/conexoes")
    # conversa
    assert "Ana" in html(bia, f"/conversa/{cid}")
    bia.post(f"/conversa/{cid}", data={"texto": "Oi! <b>bora</b>"})
    novas = ana.get(f"/conversa/{cid}/novas?depois=0").get_json()["mensagens"]
    assert novas[0]["texto"] == "Oi! <b>bora</b>" and novas[0]["minha"] is False
    # o HTML da conversa escapa a mensagem
    assert "&lt;b&gt;bora" in html(ana, f"/conversa/{cid}")


def test_badge_conta_pendentes_e_nao_lidas(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    mandar(ana, bia)
    assert '<b class="badge">1</b>' in html(bia, "/")  # só a carta real (o exemplo não conta)
    cid = id_carta(bia)
    bia.post(f"/carta/{cid}/responder", data={"acao": "retribuir"})
    ana.post(f"/conversa/{cid}", data={"texto": "oi"})
    ana.post(f"/conversa/{cid}", data={"texto": "tudo bem?"})
    assert '<b class="badge">2</b>' in html(bia, "/")  # 2 não lidas
    bia.get(f"/conversa/{cid}")
    assert '<b class="badge">' not in html(bia, "/")


def test_recusa_silenciosa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    mandar(ana, bia)
    cid = id_carta(bia)
    bia.post(f"/carta/{cid}/responder", data={"acao": "recusar"})
    assert "Aguardando" in html(ana)
    assert ana.get(f"/conversa/{cid}").status_code == 404


def test_reciproco_vira_match(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    mandar(ana, bia)
    r = mandar(bia, ana, "Também!")
    assert "Correio enviado" in r.get_data(as_text=True)
    assert "Conversas" in html(ana) and "Conversas" in html(bia)


def test_nao_manda_duas_vezes_nem_pra_quem_nao_pode(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    sem = pessoa(app, "Sem", "sem@e.com", passe=False)
    mandar(ana, bia)
    assert "já mandou" in mandar(ana, bia).get_data(as_text=True)
    assert "não tá disponível" in mandar(ana, sem).get_data(as_text=True)


def test_limite_diario(app, monkeypatch):
    from app import cartas
    monkeypatch.setattr(cartas, "LIMITE_CARTAS_DIA", 2)
    monkeypatch.setattr(cartas, "LIMITE_CARTAS_DIA_CONTA_NOVA", 2)
    ana = pessoa(app, "Ana", "ana@e.com")
    outros = [pessoa(app, f"P{i}", f"p{i}@e.com") for i in range(3)]
    mandar(ana, outros[0]); mandar(ana, outros[1])
    assert "limite" in mandar(ana, outros[2]).get_data(as_text=True)


def test_terceiro_nao_acessa_conversa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    cris = pessoa(app, "Cris", "cris@e.com")
    mandar(ana, bia)
    cid = id_carta(bia)
    bia.post(f"/carta/{cid}/responder", data={"acao": "retribuir"})
    assert cris.get(f"/conversa/{cid}").status_code == 404
    assert cris.post(f"/conversa/{cid}", data={"texto": "intruso"}).status_code == 404
    assert cris.post(f"/carta/{cid}/responder", data={"acao": "retribuir"}).status_code == 404


def test_bloquear_esconde_os_dois(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    mandar(ana, bia)
    cid = id_carta(bia)
    bia.post(f"/carta/{cid}/responder", data={"acao": "retribuir"})
    ana.post(f"/carta/{cid}/bloquear")
    assert ana.get(f"/conversa/{cid}").status_code == 404
    assert bia.get(f"/conversa/{cid}").status_code == 404
    assert "Bia," not in html(ana) and "Ana," not in html(bia)
    assert "não tá disponível" in mandar(bia, ana).get_data(as_text=True)


def test_denuncia_bloqueia_e_tres_suspendem(app):
    alvo = pessoa(app, "Chato", "chato@e.com")
    vitimas = [pessoa(app, f"V{i}", f"v{i}@e.com") for i in range(3)]
    obs = pessoa(app, "Obs", "obs@e.com")
    for v in vitimas:
        mandar(alvo, v, "msg ruim")
    for i, v in enumerate(vitimas):
        cid = id_carta(v)
        assert v.get(f"/carta/{cid}/denunciar").status_code == 200
        r = v.post(f"/carta/{cid}/denunciar", data={"motivo": "assedio"}, follow_redirects=True)
        assert "Denúncia enviada" in r.get_data(as_text=True)
        assert "msg ruim" not in html(v)  # some pra quem denunciou
        if i < 2:
            assert "Chato," in html(obs)
    assert "Chato," not in html(obs)  # suspenso após 3 denúncias


def test_apagar_conta_remove_cartas(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    mandar(ana, bia)
    ana.post("/perfil/apagar", data={"confirmo": "APAGAR"})
    assert "/carta/" not in html(bia)


def test_hora_local_campina_grande():
    from app.cartas import hora_local
    assert hora_local("2027-06-24 21:05:00") == "18:05"
    assert hora_local("lixo") == ""


def test_erro_ao_ativar_meu_par_aparece_junto_do_botao(app):
    c = pessoa(app, "Bia", "bia@e.com", ativar_par=False)
    r = c.post("/meu-par/ativar", data={"aceite": "sim"})
    assert "erro=objetivo" in r.headers["Location"]
    pagina = c.get(r.headers["Location"]).get_data(as_text=True)
    antes_do_botao = pagina.split("Ativar meu Meu par")[0]
    assert "Escolhe pelo menos uma coisa que tu procura." in antes_do_botao.split('id="ativar"')[1]
    r = c.post("/meu-par/ativar", data={"objetivo": "danca"})
    assert "erro=regras" in r.headers["Location"]
    c.post("/meu-par/ativar", data={"objetivo": "danca", "aceite": "sim"})
    assert 'id="form-ativar-par"' not in c.get("/meu-par").get_data(as_text=True)
