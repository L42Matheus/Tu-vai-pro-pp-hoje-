"""Verificação de identidade do Meu par pela Didit (documento + selfie, só +18)."""
import hashlib
import hmac
import json
import time

import pytest

from app import create_app, verificacao
from app.db import get_db

pytestmark = pytest.mark.verificacao_real

SEGREDO = "segredo-webhook"


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t",
                       "DIDIT_WEBHOOK_SECRET": SEGREDO})


def pessoa(app, nome, email):
    c = app.test_client()
    c.post("/entrar/demo", data={"nome": nome, "email": email})
    c.post("/perfil", data={"nome": nome, "nascimento": "1996-06-24", "cidade": "Recife – PE"})
    r = c.post("/passe/comprar", data={"aceite": "sim"})
    c.post(r.headers["Location"] + "/simular")
    with c.session_transaction() as s:
        c.uid = s["uid"]
    return c


def csrf(c, caminho="/meu-par/verificar"):
    c.get(caminho)
    with c.session_transaction() as s:
        return s["csrf_conta"]


def comecar(c):
    r = c.post("/meu-par/verificar", data={"csrf": csrf(c), "aceite": "sim"})
    assert r.status_code == 302 and "/meu-par/verificar/simulada/" in r.headers["Location"]
    return r.headers["Location"].rsplit("/", 1)[1]


def concluir(c, sessao, resultado):
    caminho = f"/meu-par/verificar/simulada/{sessao}"
    r = c.post(caminho, data={"csrf": csrf(c, caminho), "resultado": resultado})
    return c.get(r.headers["Location"])


def test_sem_verificacao_nao_ativa_o_meu_par(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    pagina = ana.get("/meu-par").get_data(as_text=True)
    assert "Antes, confirma que é tu" in pagina
    r = ana.post("/meu-par/ativar", data={"objetivo": "danca", "aceite": "sim"})
    assert r.headers["Location"].endswith("/meu-par/verificar")


def test_aprovado_maior_de_idade_libera_o_meu_par(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    r = concluir(ana, comecar(ana), "aprovar")
    assert r.headers["Location"].endswith("/meu-par#ativar")
    assert verificacao_de(app, ana) == "verificado"
    assert "Aprovado +18" in ana.get("/meu-par/verificar").get_data(as_text=True)


def test_documento_de_menor_bloqueia(app):
    bia = pessoa(app, "Bia", "bia@e.com")
    concluir(bia, comecar(bia), "menor")
    assert verificacao_de(app, bia) == "menor"
    assert "Acesso bloqueado" in bia.get("/meu-par/verificar").get_data(as_text=True)
    assert "só pra maiores de 18" in bia.get("/meu-par").get_data(as_text=True)


def test_recusado_pode_tentar_de_novo(app):
    caio = pessoa(app, "Caio", "caio@e.com")
    concluir(caio, comecar(caio), "recusar")
    assert verificacao_de(app, caio) == "recusada"
    assert "Tentar de novo" in caio.get("/meu-par/verificar").get_data(as_text=True)


def test_status_na_url_nao_vale_sozinho(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    sessao = comecar(ana)
    ana.get(f"/meu-par/verificar/retorno?verificationSessionId={sessao}&status=Approved")
    assert verificacao_de(app, ana) == "aberta"


def test_nao_aplica_sessao_de_outra_pessoa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    bia = pessoa(app, "Bia", "bia@e.com")
    sessao = comecar(ana)
    concluir(ana, sessao, "aprovar")
    bia.get(f"/meu-par/verificar/retorno?verificationSessionId={sessao}")
    assert verificacao_de(app, bia) == "nenhuma"


def assinar(corpo: dict, ts=None):
    bruto = json.dumps(corpo).encode()
    ts = str(ts or int(time.time()))
    return bruto, {"X-Timestamp": ts, "X-Signature": hmac.new(SEGREDO.encode(), bruto, hashlib.sha256).hexdigest(),
                   "Content-Type": "application/json"}


def evento(sessao, uid, status, idade=None):
    decisao = {"id_verifications": [{"status": "Approved", "age": idade}]} if idade is not None else None
    return {"event_id": "e1", "webhook_type": "status.updated", "session_id": sessao, "status": status,
            "vendor_data": uid, "decision": decisao}


def test_webhook_assinado_aprova_e_depois_revisao_recusa(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    sessao = comecar(ana)
    corpo, cab = assinar(evento(sessao, ana.uid, "Approved", 30))
    assert app.test_client().post("/webhooks/didit", data=corpo, headers=cab).status_code == 200
    assert verificacao_de(app, ana) == "verificado"
    corpo, cab = assinar(evento(sessao, ana.uid, "Declined"))
    app.test_client().post("/webhooks/didit", data=corpo, headers=cab)
    assert verificacao_de(app, ana) == "recusada"


def test_webhook_sem_assinatura_ou_velho_e_recusado(app):
    ana = pessoa(app, "Ana", "ana@e.com")
    sessao = comecar(ana)
    corpo, cab = assinar(evento(sessao, ana.uid, "Approved", 30))
    cab["X-Signature"] = "0" * 64
    assert app.test_client().post("/webhooks/didit", data=corpo, headers=cab).status_code == 401
    corpo, cab = assinar(evento(sessao, ana.uid, "Approved", 30), ts=int(time.time()) - 3600)
    assert app.test_client().post("/webhooks/didit", data=corpo, headers=cab).status_code == 401
    assert verificacao_de(app, ana) == "aberta"


def test_assinatura_v2_json_canonico():
    corpo = json.dumps({"b": 1.0, "a": "ç"}).encode()
    canonico = json.dumps({"a": "ç", "b": 1}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    sig = hmac.new(SEGREDO.encode(), canonico.encode(), hashlib.sha256).hexdigest()
    agora = int(time.time())
    assert verificacao.assinatura_valida(corpo, {"X-Timestamp": str(agora), "X-Signature-V2": sig}, SEGREDO)


def test_sem_didit_configurada_fica_indisponivel(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "SECRET_KEY": "t"})
    ana = pessoa(app, "Ana", "ana@e.com")
    monkeypatch.setattr("app.auth.demo_disponivel", lambda: False)
    assert "ainda não está disponível" in ana.get("/meu-par/verificar").get_data(as_text=True)


def verificacao_de(app, c):
    with app.app_context():
        get_db()
        return verificacao.situacao(c.uid)["status"]
