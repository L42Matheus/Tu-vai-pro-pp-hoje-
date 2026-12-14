"""Verificação de identidade do Meu par, feita pela Didit (didit.me).

Fluxo:
1. A pessoa abre /meu-par/verificar e aceita o uso dos dados só pra isso.
2. O app cria uma sessão na Didit e manda a pessoa pra página dela:
   foto do RG ou da CNH + selfie com prova de vida (a Didit compara o rosto com o do documento).
3. A Didit devolve o resultado de dois jeitos (os dois chegam no mesmo lugar):
   - a pessoa volta pra /meu-par/verificar/retorno e o app consulta a decisão na API;
   - a Didit avisa o servidor por webhook em /webhooks/didit (assinado).
4. Aprovada E com 18 anos ou mais pelo documento = perfil verificado. Senão, acesso bloqueado.

O app não guarda documento, selfie nem data de nascimento: só o resultado e a data.
Configuração (variáveis do Railway): DIDIT_API_KEY, DIDIT_WORKFLOW_ID e DIDIT_WEBHOOK_SECRET.
Sem elas, a verificação fica indisponível (no computador, em modo de teste, roda simulada).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import requer_social
from .contas_email import validar_formulario
from .db import get_db

bp = Blueprint("verificacao", __name__)

DIDIT_API = "https://verification.didit.me/v3"
IDADE_MINIMA = 18
SESSOES_POR_DIA = 3
TOLERANCIA_WEBHOOK = 300  # segundos

# Status da Didit -> status guardado aqui
STATUS = {
    "Approved": "aprovada",
    "Declined": "recusada",
    "In Review": "analise",
    "Expired": "expirada",
    "Abandoned": "expirada",
    "Kyc Expired": "expirada",
}
MOTIVOS = {
    "recusada": "Não deu pra confirmar tua identidade. Confere se o documento está nítido e se a selfie mostra bem teu rosto.",
    "menor": "O Meu par é só pra maiores de 18 anos.",
    "expirada": "A verificação não foi concluída a tempo. Começa de novo.",
}


class ErroVerificacao(Exception):
    pass


# ------------------------------------------------------------------ provedores
class Didit:
    simulado = False

    def __init__(self, chave: str, workflow: str, timeout: float = 15):
        self.chave = chave
        self.workflow = workflow
        self.timeout = timeout

    def _req(self, metodo: str, caminho: str, corpo: dict | None = None) -> dict:
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(DIDIT_API + caminho, data=dados, method=metodo)
        req.add_header("x-api-key", self.chave)
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode(errors="replace")[:300]
            raise ErroVerificacao(f"Didit respondeu {e.code}: {detalhe}") from e
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise ErroVerificacao(f"Sem conexão com a Didit: {e}") from e

    def criar_sessao(self, uid: str, retorno: str) -> tuple[str, str]:
        r = self._req("POST", "/session/", {
            "workflow_id": self.workflow, "vendor_data": uid, "callback": retorno, "language": "pt",
        })
        if not r.get("session_id") or not r.get("url"):
            raise ErroVerificacao("A Didit não devolveu o link da verificação.")
        return r["session_id"], r["url"]

    def decisao(self, sessao: str) -> dict:
        return self._req("GET", f"/session/{sessao}/decision/")


class DiditSimulado:
    """Só no computador (modo de teste): a "página da Didit" é uma tela do próprio app."""
    simulado = True
    resultados: dict[str, dict] = {}

    def criar_sessao(self, uid: str, retorno: str) -> tuple[str, str]:
        sessao = f"sim-{uuid.uuid4().hex[:12]}"
        self.resultados[sessao] = {"session_id": sessao, "status": "In Progress", "vendor_data": uid}
        return sessao, url_for("verificacao.simulada", sessao=sessao)

    def decisao(self, sessao: str) -> dict:
        return self.resultados.get(sessao, {"session_id": sessao, "status": "Not Started"})


def provedor():
    cfg = current_app.config
    if cfg.get("DIDIT_API_KEY") and cfg.get("DIDIT_WORKFLOW_ID"):
        return Didit(cfg["DIDIT_API_KEY"], cfg["DIDIT_WORKFLOW_ID"])
    from .auth import demo_disponivel
    return DiditSimulado() if demo_disponivel() else None


# ------------------------------------------------------------------ situação
def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def situacao(uid: str) -> dict:
    """{'status': 'verificado' | 'analise' | 'aberta' | 'recusada' | 'menor' | 'expirada' | 'nenhuma', 'motivo': ...}"""
    db = get_db()
    u = db.execute("SELECT verificado_em FROM usuarios WHERE id = ?", (uid,)).fetchone()
    if u and u["verificado_em"]:
        return {"status": "verificado", "motivo": None}
    v = db.execute("SELECT status, motivo FROM verificacoes WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                   (uid,)).fetchone()
    if not v:
        return {"status": "nenhuma", "motivo": None}
    status = "menor" if v["motivo"] == "menor" else v["status"]
    return {"status": status, "motivo": MOTIVOS.get(v["motivo"] or status)}


def verificado(uid: str) -> bool:
    return situacao(uid)["status"] == "verificado"


def _idade(decisao: dict) -> int | None:
    """Idade pelo documento lido pela Didit (o primeiro documento aprovado da sessão)."""
    for doc in decisao.get("id_verifications") or []:
        if doc.get("age") is not None:
            try:
                return int(doc["age"])
            except (TypeError, ValueError):
                pass
        nascimento = doc.get("date_of_birth")
        if nascimento:
            try:
                n = date.fromisoformat(nascimento)
            except ValueError:
                continue
            hoje = date.today()
            return hoje.year - n.year - ((hoje.month, hoje.day) < (n.month, n.day))
    return None


def aplicar(sessao: str, decisao: dict) -> str | None:
    """Grava o resultado de uma sessão. Devolve o status novo (ou None se a sessão não é nossa)."""
    db = get_db()
    v = db.execute("SELECT id, user_id FROM verificacoes WHERE sessao = ?", (sessao,)).fetchone()
    if not v:
        return None
    if str(decisao.get("vendor_data") or v["user_id"]) != v["user_id"]:
        return None  # sessão de outra pessoa: ignora
    status = STATUS.get(decisao.get("status"), "aberta")
    motivo = None
    if status == "aprovada":
        idade = _idade(decisao)
        if idade is None or idade < IDADE_MINIMA:
            status, motivo = "recusada", "menor" if idade is not None else "recusada"
    elif status in ("recusada", "expirada"):
        motivo = status
    db.execute("UPDATE verificacoes SET status = ?, motivo = ?, atualizado_em = ? WHERE id = ?",
               (status, motivo, _agora(), v["id"]))
    if status == "aprovada":
        db.execute("UPDATE usuarios SET verificado_em = COALESCE(verificado_em, ?) WHERE id = ?",
                   (_agora(), v["user_id"]))
    elif status in ("recusada", "expirada"):
        # Uma revisão manual na Didit pode mudar o resultado depois: aí a verificação deixa de valer.
        ultima = db.execute("SELECT id FROM verificacoes WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                            (v["user_id"],)).fetchone()
        if ultima and ultima["id"] == v["id"]:
            db.execute("UPDATE usuarios SET verificado_em = NULL WHERE id = ?", (v["user_id"],))
            db.execute("UPDATE usuarios SET meu_par_ativo = 0 WHERE id = ?", (v["user_id"],))
    db.commit()
    return status


def _endereco_retorno() -> str:
    base = (current_app.config.get("AUTH_PUBLIC_URL") or "").rstrip("/")
    caminho = url_for("verificacao.retorno")
    return base + caminho if base else url_for("verificacao.retorno", _external=True)


# ------------------------------------------------------------------ telas
@bp.get("/meu-par/verificar")
@requer_social
def pagina():
    return render_template("verificar.html", situacao=situacao(g.uid), disponivel=provedor() is not None)


@bp.post("/meu-par/verificar")
@requer_social
def comecar():
    validar_formulario()
    if verificado(g.uid):
        return redirect(url_for("main.meu_par"))
    if request.form.get("aceite") != "sim":
        flash("Pra verificar, aceita o uso do documento e da selfie só pra isso.")
        return redirect(url_for("verificacao.pagina"))
    prov = provedor()
    if prov is None:
        flash("A verificação ainda não está disponível. Tenta de novo mais tarde.")
        return redirect(url_for("verificacao.pagina"))
    db = get_db()
    ontem = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    tentativas = db.execute("SELECT COUNT(*) FROM verificacoes WHERE user_id = ? AND criado_em > ?",
                            (g.uid, ontem)).fetchone()[0]
    if tentativas >= SESSOES_POR_DIA:
        flash("Tu já tentou verificar muitas vezes hoje. Tenta de novo amanhã.")
        return redirect(url_for("verificacao.pagina"))
    try:
        sessao, url = prov.criar_sessao(g.uid, _endereco_retorno())
    except ErroVerificacao as erro:
        current_app.logger.warning("Didit: não criou a sessão: %s", erro)
        flash("Não deu pra abrir a verificação agora. Tenta de novo em alguns minutos.")
        return redirect(url_for("verificacao.pagina"))
    # A Didit devolve a mesma sessão se a pessoa já tinha uma aberta.
    if not db.execute("SELECT 1 FROM verificacoes WHERE sessao = ?", (sessao,)).fetchone():
        db.execute("INSERT INTO verificacoes (user_id, sessao) VALUES (?, ?)", (g.uid, sessao))
        db.commit()
    return redirect(url)


@bp.get("/meu-par/verificar/retorno")
@requer_social
def retorno():
    sessao = request.args.get("verificationSessionId", "")
    v = get_db().execute("SELECT 1 FROM verificacoes WHERE sessao = ? AND user_id = ?", (sessao, g.uid)).fetchone()
    prov = provedor()
    if v and prov is not None:
        try:
            # O status que vem na URL não vale nada sozinho: o resultado é consultado na Didit.
            aplicar(sessao, prov.decisao(sessao))
        except ErroVerificacao as erro:
            current_app.logger.warning("Didit: não consultou a decisão: %s", erro)
    s = situacao(g.uid)["status"]
    if s == "verificado":
        flash("Identidade confirmada! Agora é só ativar o Meu par.")
        return redirect(url_for("main.meu_par") + "#ativar")
    if s == "menor":
        flash(MOTIVOS["menor"])
    elif s == "recusada":
        flash(MOTIVOS["recusada"])
    elif s in ("analise", "aberta"):
        flash("Recebemos tua verificação. Assim que sair o resultado, o Meu par libera.")
    return redirect(url_for("verificacao.pagina"))


@bp.post("/webhooks/didit")
def webhook():
    segredo = current_app.config.get("DIDIT_WEBHOOK_SECRET")
    if not segredo:
        abort(503)
    corpo = request.get_data()
    if not assinatura_valida(corpo, request.headers, segredo):
        abort(401)
    try:
        evento = json.loads(corpo)
    except ValueError:
        abort(400)
    if evento.get("webhook_type") in ("status.updated", "data.updated") and evento.get("session_id"):
        decisao = evento.get("decision") or {}
        decisao = {**decisao, "status": evento.get("status") or decisao.get("status"),
                   "vendor_data": evento.get("vendor_data") or decisao.get("vendor_data")}
        if decisao["status"] == "Approved" and not decisao.get("id_verifications"):
            prov = provedor()  # sem os dados do documento no aviso: busca a decisão completa
            if prov is not None:
                try:
                    decisao = prov.decisao(evento["session_id"])
                except ErroVerificacao:
                    abort(503)  # a Didit tenta de novo
        aplicar(evento["session_id"], decisao)
    return jsonify(ok=True)


def _sem_float_inteiro(valor):
    if isinstance(valor, dict):
        return {k: _sem_float_inteiro(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_sem_float_inteiro(v) for v in valor]
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    return valor


def assinatura_valida(corpo: bytes, cabecalhos, segredo: str, agora: int | None = None) -> bool:
    """Confere a assinatura HMAC-SHA256 da Didit (X-Signature-V2 ou X-Signature) e o horário."""
    try:
        ts = int(cabecalhos.get("X-Timestamp", ""))
    except (TypeError, ValueError):
        return False
    if abs((agora if agora is not None else int(time.time())) - ts) > TOLERANCIA_WEBHOOK:
        return False
    chave = segredo.encode()
    candidatos = []
    try:
        canonico = json.dumps(_sem_float_inteiro(json.loads(corpo)), sort_keys=True,
                              separators=(",", ":"), ensure_ascii=False)
        candidatos.append((cabecalhos.get("X-Signature-V2"),
                           hmac.new(chave, canonico.encode(), hashlib.sha256).hexdigest()))
    except (ValueError, TypeError):
        pass
    candidatos.append((cabecalhos.get("X-Signature"), hmac.new(chave, corpo, hashlib.sha256).hexdigest()))
    return any(assinado and hmac.compare_digest(str(assinado), esperado) for assinado, esperado in candidatos)


# ------------------------------------------------------------------ simulação (só no computador)
@bp.route("/meu-par/verificar/simulada/<sessao>", methods=["GET", "POST"])
@requer_social
def simulada(sessao):
    prov = provedor()
    if not isinstance(prov, DiditSimulado) or sessao not in DiditSimulado.resultados:
        abort(404)
    if request.method == "POST":
        validar_formulario()
        resultado = request.form.get("resultado")
        idade = 17 if resultado == "menor" else 25
        nascimento = date.today().replace(year=date.today().year - idade).isoformat()
        DiditSimulado.resultados[sessao] = {
            "session_id": sessao, "vendor_data": g.uid,
            "status": "Declined" if resultado == "recusar" else "Approved",
            "id_verifications": [{"status": "Approved", "age": idade, "date_of_birth": nascimento}],
        }
        return redirect(url_for("verificacao.retorno", verificationSessionId=sessao, status="Approved"))
    return render_template("verificar_simulada.html", sessao=sessao)
