"""Área da loja: quem vende no PP tem conta própria, separada da conta de usuário.

- A loja cria a conta (e-mail e senha), cadastra uma ou mais barracas, monta o cardápio
  (até 5 itens no plano Barraca, até 10 no Destaque) e paga o plano da temporada por Pix.
- Depois de paga, a barraca vai pra moderação; aprovada, aparece no PP Market.
- O app não intermedeia venda: o cliente fala direto com a loja pelo WhatsApp.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import quote

from flask import (Blueprint, Response, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import data
from .contas_email import METODO_SENHA, _email, _limitar, validar_formulario
from .db import get_db
from .feed import preparar_foto
from .market import CATEGORIAS, CATEGORIAS_POR_ID, instagram_limpo, whatsapp_limpo
from .pagamentos import APROVADO, CANCELADO, EXPIRADO, PENDENTE, ErroPagamento

bp = Blueprint("lojista", __name__)

STATUS = {"rascunho": "Rascunho", "em_analise": "Em análise", "aprovada": "No ar", "recusada": "Não aprovada"}
LIMITES = {"nome": 40, "descricao": 280, "onde": 80}
LIMITES_ITEM = {"nome": 40, "preco": 20, "descricao": 90}
MAX_DESTAQUES = 5


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def preco(centavos: int) -> str:
    return f"R$ {centavos // 100},{centavos % 100:02d}"


# ------------------------------------------------------------------ sessão da loja
def lojista_atual():
    if "lojista" not in g:
        lid = session.get("lojista")
        g.lojista = get_db().execute("SELECT * FROM lojistas WHERE id = ?", (lid,)).fetchone() if lid else None
    return g.lojista


def requer_lojista(view):
    @wraps(view)
    def envolvida(*args, **kwargs):
        if lojista_atual() is None:
            return redirect(url_for("lojista.entrar", proximo=request.path))
        return view(*args, **kwargs)
    return envolvida


@bp.app_context_processor
def contexto_lojista():
    return {"lojista_logado": session.get("lojista") is not None}


def _barraca_minha(bid: int):
    r = get_db().execute("SELECT * FROM barracas WHERE id = ? AND lojista_id = ?", (bid, lojista_atual()["id"])).fetchone()
    if r is None:
        abort(404)
    return r


# ------------------------------------------------------------------ planos e preços
def vagas_fundador() -> int:
    usadas = get_db().execute(
        "SELECT COUNT(*) FROM barracas WHERE pago_em IS NOT NULL AND plano = 'barraca' AND preco_centavos = ?",
        (data.FUNDADORES_CENTAVOS,)).fetchone()[0]
    return max(0, data.FUNDADORES_VAGAS - usadas)


def preco_do_plano(plano: str) -> int:
    if plano == "barraca" and vagas_fundador() > 0:
        return data.FUNDADORES_CENTAVOS
    return data.PLANOS_LOJA[plano]["centavos"]


def _planos():
    return {k: {**v, "preco": preco(v["centavos"]), "agora": preco(preco_do_plano(k))} for k, v in data.PLANOS_LOJA.items()}


# ------------------------------------------------------------------ página de entrada e conta
@bp.get("/lojista")
def inicio():
    if lojista_atual():
        return redirect(url_for("lojista.painel"))
    return render_template("lojista/inicio.html", planos=_planos(), vagas=vagas_fundador(),
                           preco_fundador=preco(data.FUNDADORES_CENTAVOS))


@bp.get("/lojista/planos")
def planos():
    return render_template("lojista/planos.html", planos=_planos(), vagas=vagas_fundador(),
                           preco_fundador=preco(data.FUNDADORES_CENTAVOS))


@bp.route("/lojista/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "GET":
        return render_template("lojista/conta.html", modo="cadastro")
    validar_formulario()
    email = _email()
    nome = " ".join((request.form.get("nome") or "").split())[:60]
    loja = " ".join((request.form.get("loja") or "").split())[:LIMITES["nome"]]
    senha = request.form.get("senha") or ""
    _limitar("lojista_cadastro", email or "-")
    erro = None
    if not email:
        erro = "Coloca um e-mail válido."
    elif "loja" in request.form and len(loja) < 2:
        erro = "Coloca o nome da loja."
    elif len(nome) < 2:
        erro = "Coloca teu nome (de quem responde pela loja)."
    elif not 8 <= len(senha) <= 128:
        erro = "A senha precisa ter de 8 a 128 caracteres."
    elif get_db().execute("SELECT 1 FROM lojistas WHERE email = ?", (email,)).fetchone():
        erro = "Já existe uma loja com esse e-mail. Entra na tua conta."
    if erro:
        flash(erro)
        return render_template("lojista/conta.html", modo="cadastro", form={"nome": nome, "email": email, "loja": loja}), 400
    lid = uuid.uuid4().hex
    db = get_db()
    db.execute("INSERT INTO lojistas (id, email, nome, senha_hash, logado_em) VALUES (?, ?, ?, ?, ?)",
               (lid, email, nome, generate_password_hash(senha, method=METODO_SENHA), _agora()))
    bid = None
    if loja:
        # a barraca já nasce com o nome da loja; o resto (categoria, descrição, contatos) completa no perfil
        bid = db.execute("INSERT INTO barracas (lojista_id, nome, categoria, descricao) VALUES (?, ?, 'outros', '')",
                         (lid, loja)).lastrowid
    db.commit()
    session["lojista"] = lid
    if bid:
        flash(f"Conta criada! Agora completa o perfil da {loja}.")
        return redirect(url_for("lojista.editar_perfil", bid=bid))
    flash("Conta da loja criada! Agora cadastra tua barraca.")
    return redirect(url_for("lojista.painel"))


@bp.route("/lojista/entrar", methods=["GET", "POST"])
def entrar():
    proximo = request.values.get("proximo") or ""
    if not proximo.startswith("/lojista"):
        proximo = url_for("lojista.painel")
    if request.method == "GET":
        if lojista_atual():
            return redirect(proximo)
        return render_template("lojista/conta.html", modo="entrar", proximo=proximo)
    validar_formulario()
    email = _email()
    senha = request.form.get("senha") or ""
    _limitar("lojista_entrar", email or "-")
    db = get_db()
    conta = db.execute("SELECT * FROM lojistas WHERE email = ?", (email,)).fetchone() if email else None
    if conta is None or len(senha) > 128 or not check_password_hash(conta["senha_hash"], senha):
        flash("E-mail ou senha não conferem.")
        return render_template("lojista/conta.html", modo="entrar", proximo=proximo, form={"email": email}), 400
    db.execute("UPDATE lojistas SET logado_em = ? WHERE id = ?", (_agora(), conta["id"]))
    db.commit()
    session["lojista"] = conta["id"]
    return redirect(proximo)


@bp.post("/lojista/sair")
def sair():
    validar_formulario()
    session.pop("lojista", None)
    flash("Tu saiu da área da loja.")
    return redirect(url_for("lojista.inicio"))


# ------------------------------------------------------------------ painel
def _itens(bid: int) -> list:
    return [dict(r) for r in get_db().execute(
        "SELECT * FROM barraca_itens WHERE barraca_id = ? ORDER BY destaque DESC, ordem, id", (bid,))]


def _montar(r, com_itens=False) -> dict:
    b = {k: r[k] for k in r.keys() if k != "logo"}
    b["tem_logo"] = r["logo"] is not None
    b["categoria_info"] = CATEGORIAS_POR_ID.get(r["categoria"], CATEGORIAS_POR_ID["outros"])
    b["status_nome"] = STATUS[r["status"]]
    b["plano_info"] = data.PLANOS_LOJA.get(r["plano"], data.PLANOS_LOJA["barraca"])
    b["link_instagram"] = f"https://instagram.com/{r['instagram']}" if r["instagram"] else None
    if com_itens:
        b["itens"] = _itens(r["id"])
    return b


@bp.get("/lojista/painel")
@requer_lojista
def painel():
    rows = get_db().execute("SELECT * FROM barracas WHERE lojista_id = ? ORDER BY id", (lojista_atual()["id"],)).fetchall()
    return render_template("lojista/painel.html", barracas=[_montar(r) for r in rows], lojista=lojista_atual())


def _ler_perfil():
    form = {campo: " ".join((request.form.get(campo) or "").split())[:limite] for campo, limite in LIMITES.items()}
    form["categoria"] = request.form.get("categoria")
    form["whatsapp"] = (request.form.get("whatsapp") or "").strip()
    form["instagram"] = (request.form.get("instagram") or "").strip()
    erros = []
    if len(form["nome"]) < 2:
        erros.append("Dá um nome pra tua barraca.")
    if form["categoria"] not in CATEGORIAS_POR_ID:
        erros.append("Escolhe uma categoria.")
    if len(form["descricao"]) < 10:
        erros.append("Conta em pelo menos uma frase o que tua barraca vende.")
    try:
        form["whatsapp_ok"] = whatsapp_limpo(form["whatsapp"])
    except ValueError:
        form["whatsapp_ok"] = None
        erros.append("WhatsApp inválido. Usa DDD + número, ex.: (83) 99999-9999.")
    try:
        form["instagram_ok"] = instagram_limpo(form["instagram"])
    except ValueError:
        form["instagram_ok"] = None
        erros.append("Instagram inválido. Usa só o @, ex.: @minhabarraca.")
    if not form["whatsapp_ok"] and not erros:
        erros.append("Coloca o WhatsApp da barraca: é por ele que o cliente faz o pedido.")
    form["logo"] = None
    arquivo = request.files.get("logo")
    if arquivo and arquivo.filename:
        form["logo"] = preparar_foto(arquivo)
        if form["logo"] is None:
            erros.append("Logo inválida. Usa JPG, PNG ou WebP de até 3 MB.")
    return form, erros


@bp.route("/lojista/barraca/nova", methods=["GET", "POST"])
@requer_lojista
def nova_barraca():
    if request.method == "GET":
        return render_template("lojista/perfil.html", barraca=None, form={}, categorias=CATEGORIAS, limites=LIMITES)
    validar_formulario()
    form, erros = _ler_perfil()
    if erros:
        for e in erros:
            flash(e)
        return render_template("lojista/perfil.html", barraca=None, form=form, categorias=CATEGORIAS, limites=LIMITES), 400
    db = get_db()
    bid = db.execute(
        """INSERT INTO barracas (lojista_id, nome, categoria, descricao, onde, whatsapp, instagram, logo)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (lojista_atual()["id"], form["nome"], form["categoria"], form["descricao"], form["onde"] or None,
         form["whatsapp_ok"], form["instagram_ok"], form["logo"])).lastrowid
    db.commit()
    flash("Barraca criada! Agora monta o cardápio.")
    return redirect(url_for("lojista.barraca", bid=bid))


@bp.route("/lojista/barraca/<int:bid>/perfil", methods=["GET", "POST"])
@requer_lojista
def editar_perfil(bid):
    r = _barraca_minha(bid)
    if request.method == "GET":
        return render_template("lojista/perfil.html", barraca=_montar(r), form=dict(r), categorias=CATEGORIAS, limites=LIMITES)
    validar_formulario()
    form, erros = _ler_perfil()
    if erros:
        for e in erros:
            flash(e)
        return render_template("lojista/perfil.html", barraca=_montar(r), form=form, categorias=CATEGORIAS, limites=LIMITES), 400
    db = get_db()
    # barraca já no ar continua no ar; a moderação só confere a mudança
    db.execute("""UPDATE barracas SET nome = ?, categoria = ?, descricao = ?, onde = ?, whatsapp = ?, instagram = ?,
                      atualizado_em = ?, revisar = CASE WHEN status = 'aprovada' THEN 1 ELSE revisar END,
                      status = CASE WHEN status = 'recusada' AND pago_em IS NOT NULL THEN 'em_analise' ELSE status END
                  WHERE id = ?""",
               (form["nome"], form["categoria"], form["descricao"], form["onde"] or None, form["whatsapp_ok"],
                form["instagram_ok"], _agora(), bid))
    if form["logo"] is not None or request.form.get("remover_logo") == "sim":
        db.execute("UPDATE barracas SET logo = ? WHERE id = ?", (form["logo"], bid))
    db.commit()
    flash("Perfil salvo.")
    return redirect(url_for("lojista.barraca", bid=bid))


@bp.get("/lojista/barraca/<int:bid>")
@requer_lojista
def barraca(bid):
    b = _montar(_barraca_minha(bid), com_itens=True)
    pendente = get_db().execute(
        "SELECT * FROM barraca_pagamentos WHERE barraca_id = ? AND status = ? ORDER BY id DESC LIMIT 1",
        (bid, PENDENTE)).fetchone()
    return render_template("lojista/barraca.html", b=b, planos=_planos(), vagas=vagas_fundador(), pendente=pendente,
                           max_itens=b["plano_info"]["itens"], max_destaques=MAX_DESTAQUES, limites=LIMITES_ITEM)


# ------------------------------------------------------------------ cardápio
def _ler_item():
    item = {k: " ".join((request.form.get(k) or "").split())[:v] for k, v in LIMITES_ITEM.items()}
    if len(item["nome"]) < 2:
        abort(400)
    return item


@bp.post("/lojista/barraca/<int:bid>/itens")
@requer_lojista
def novo_item(bid):
    validar_formulario()
    r = _barraca_minha(bid)
    item = _ler_item()
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM barraca_itens WHERE barraca_id = ?", (bid,)).fetchone()[0]
    limite = data.PLANOS_LOJA[r["plano"]]["itens"]
    if total >= limite:
        flash(f"O plano {data.PLANOS_LOJA[r['plano']]['nome']} vai até {limite} itens. "
              + ("Passa pro Destaque pra ter até 10." if r["plano"] == "barraca" else ""))
        return redirect(url_for("lojista.barraca", bid=bid) + "#cardapio")
    destaques = db.execute("SELECT COUNT(*) FROM barraca_itens WHERE barraca_id = ? AND destaque = 1", (bid,)).fetchone()[0]
    db.execute("INSERT INTO barraca_itens (barraca_id, nome, preco, descricao, destaque, ordem) VALUES (?, ?, ?, ?, ?, ?)",
               (bid, item["nome"], item["preco"] or None, item["descricao"] or None,
                1 if request.form.get("destaque") == "sim" and destaques < MAX_DESTAQUES else 0, total))
    db.commit()
    return redirect(url_for("lojista.barraca", bid=bid) + "#cardapio")


@bp.post("/lojista/barraca/<int:bid>/itens/<int:iid>/<acao>")
@requer_lojista
def item(bid, iid, acao):
    validar_formulario()
    _barraca_minha(bid)
    db = get_db()
    it = db.execute("SELECT * FROM barraca_itens WHERE id = ? AND barraca_id = ?", (iid, bid)).fetchone()
    if it is None or acao not in ("editar", "apagar", "esgotado", "destaque"):
        abort(404)
    if acao == "apagar":
        db.execute("DELETE FROM barraca_itens WHERE id = ?", (iid,))
    elif acao == "esgotado":
        db.execute("UPDATE barraca_itens SET esgotado = 1 - esgotado WHERE id = ?", (iid,))
    elif acao == "destaque":
        if not it["destaque"]:
            n = db.execute("SELECT COUNT(*) FROM barraca_itens WHERE barraca_id = ? AND destaque = 1", (bid,)).fetchone()[0]
            if n >= MAX_DESTAQUES:
                flash(f"No máximo {MAX_DESTAQUES} itens em destaque.")
                return redirect(url_for("lojista.barraca", bid=bid) + "#cardapio")
        db.execute("UPDATE barraca_itens SET destaque = 1 - destaque WHERE id = ?", (iid,))
    else:
        novo = _ler_item()
        db.execute("UPDATE barraca_itens SET nome = ?, preco = ?, descricao = ? WHERE id = ?",
                   (novo["nome"], novo["preco"] or None, novo["descricao"] or None, iid))
    db.commit()
    return redirect(url_for("lojista.barraca", bid=bid) + "#cardapio")


# ------------------------------------------------------------------ plano e pagamento
def provedor():
    return current_app.extensions["pagamentos"]


def _definir_status(pid: int, novo: str, anterior: str = PENDENTE) -> str:
    db = get_db()
    agora = _agora()
    alterado = db.execute(
        """UPDATE barraca_pagamentos SET status = ?,
           aprovado_em = CASE WHEN ? = 'aprovado' THEN COALESCE(aprovado_em, ?) ELSE aprovado_em END
           WHERE id = ? AND status = ?""", (novo, novo, agora, pid, anterior))
    if alterado.rowcount and novo == APROVADO:
        pag = db.execute("SELECT * FROM barraca_pagamentos WHERE id = ?", (pid,)).fetchone()
        db.execute("""UPDATE barracas SET plano = ?, preco_centavos = ?, pago_em = COALESCE(pago_em, ?),
                          status = CASE WHEN status IN ('rascunho', 'recusada') THEN 'em_analise' ELSE status END
                      WHERE id = ?""", (pag["plano"], pag["valor_centavos"], agora, pag["barraca_id"]))
    db.commit()
    return db.execute("SELECT status FROM barraca_pagamentos WHERE id = ?", (pid,)).fetchone()["status"]


def _sincronizar(row) -> str:
    if row["status"] != PENDENTE:
        return row["status"]
    novo = PENDENTE
    if row["provedor"] == provedor().nome and row["externo_id"]:
        try:
            novo = provedor().consultar(row["externo_id"])
        except ErroPagamento as e:
            current_app.logger.warning("Falha ao consultar pagamento de barraca %s: %s", row["id"], e)
    if novo == PENDENTE and row["expira_em"] and row["expira_em"] < datetime.now(timezone.utc).isoformat():
        novo = EXPIRADO
    return _definir_status(row["id"], novo) if novo != row["status"] else novo


@bp.post("/lojista/barraca/<int:bid>/plano")
@requer_lojista
def escolher_plano(bid):
    """Antes de pagar, a loja pode trocar de plano (o limite de itens acompanha)."""
    validar_formulario()
    r = _barraca_minha(bid)
    plano = request.form.get("plano")
    if plano not in data.PLANOS_LOJA or r["pago_em"]:
        abort(400)
    db = get_db()
    itens = db.execute("SELECT COUNT(*) FROM barraca_itens WHERE barraca_id = ?", (bid,)).fetchone()[0]
    if itens > data.PLANOS_LOJA[plano]["itens"]:
        flash(f"Esse plano vai até {data.PLANOS_LOJA[plano]['itens']} itens. Apaga alguns antes de trocar.")
    else:
        db.execute("UPDATE barracas SET plano = ? WHERE id = ?", (plano, bid))
        db.commit()
    return redirect(url_for("lojista.barraca", bid=bid) + "#plano")


@bp.post("/lojista/barraca/<int:bid>/pagar")
@requer_lojista
def pagar(bid):
    validar_formulario()
    r = _barraca_minha(bid)
    if r["pago_em"]:
        return redirect(url_for("lojista.barraca", bid=bid))
    if request.form.get("aceite") != "sim":
        flash("Pra pagar, confirma que leu as condições do plano.")
        return redirect(url_for("lojista.barraca", bid=bid) + "#plano")
    db = get_db()
    if not db.execute("SELECT 1 FROM barraca_itens WHERE barraca_id = ?", (bid,)).fetchone():
        flash("Coloca pelo menos um item no cardápio antes de publicar.")
        return redirect(url_for("lojista.barraca", bid=bid) + "#cardapio")
    pendente = db.execute("SELECT * FROM barraca_pagamentos WHERE barraca_id = ? AND status = ? ORDER BY id DESC LIMIT 1",
                          (bid, PENDENTE)).fetchone()
    if pendente and _sincronizar(pendente) == PENDENTE and pendente["plano"] == r["plano"]:
        return redirect(url_for("lojista.pagamento", pid=pendente["id"]))
    p = provedor()
    valor = preco_do_plano(r["plano"])
    pid = db.execute("INSERT INTO barraca_pagamentos (barraca_id, plano, valor_centavos, provedor) VALUES (?, ?, ?, ?)",
                     (bid, r["plano"], valor, p.nome)).lastrowid
    db.commit()
    notificacao = None
    if p.nome == "mercadopago":
        notificacao = url_for("passe.webhook_mp", _external=True)
        if "localhost" in notificacao or "127.0.0.1" in notificacao:
            notificacao = None
    try:
        cob = p.criar_pix(valor, f"Plano {data.PLANOS_LOJA[r['plano']]['nome']} - São João 2027", lojista_atual()["email"],
                          f"tuvai-loja-{pid}", notificacao)
    except ErroPagamento as e:
        current_app.logger.error("Falha ao criar Pix da barraca: %s", e)
        db.execute("DELETE FROM barraca_pagamentos WHERE id = ?", (pid,))
        db.commit()
        flash("Não deu pra gerar o Pix agora. Tenta de novo em instantes.")
        return redirect(url_for("lojista.barraca", bid=bid) + "#plano")
    db.execute("UPDATE barraca_pagamentos SET externo_id = ?, pix_copia_cola = ?, qr_base64 = ?, expira_em = ? WHERE id = ?",
               (cob.externo_id, cob.pix_copia_cola, cob.qr_base64, cob.expira_em, pid))
    db.commit()
    if cob.status != PENDENTE:
        _definir_status(pid, cob.status)
    return redirect(url_for("lojista.pagamento", pid=pid))


def _pagamento_meu(pid: int):
    row = get_db().execute(
        """SELECT p.*, b.nome AS barraca_nome FROM barraca_pagamentos p JOIN barracas b ON b.id = p.barraca_id
           WHERE p.id = ? AND b.lojista_id = ?""", (pid, lojista_atual()["id"])).fetchone()
    if row is None:
        abort(404)
    return row


@bp.get("/lojista/pagamento/<int:pid>")
@requer_lojista
def pagamento(pid):
    row = _pagamento_meu(pid)
    status = _sincronizar(row)
    return render_template("lojista/pagamento.html", pag=row, status=status, valor=preco(row["valor_centavos"]),
                           plano=data.PLANOS_LOJA[row["plano"]], demo=provedor().demonstracao)


@bp.get("/lojista/pagamento/<int:pid>/status")
@requer_lojista
def status_pagamento(pid):
    return jsonify(status=_sincronizar(_pagamento_meu(pid)))


@bp.post("/lojista/pagamento/<int:pid>/simular")
@requer_lojista
def simular(pid):
    """Só no modo demonstração: aprova sem cobrar."""
    validar_formulario()
    row = _pagamento_meu(pid)
    if not provedor().demonstracao or row["provedor"] != "simulado":
        abort(404)
    if row["status"] == PENDENTE:
        _definir_status(pid, APROVADO)
    return redirect(url_for("lojista.pagamento", pid=pid))


def webhook_mercadopago(externo: str) -> bool:
    """Chamado pelo webhook do Mercado Pago quando o pagamento não é do Passe. Devolve True se era de barraca."""
    row = get_db().execute("SELECT * FROM barraca_pagamentos WHERE provedor = 'mercadopago' AND externo_id = ?",
                           (externo,)).fetchone()
    if row is None:
        return False
    novo = provedor().consultar(externo)
    if novo != row["status"]:
        _definir_status(row["id"], novo, row["status"])
    return True


# ------------------------------------------------------------------ público: página da barraca
def _pode_ver(r) -> bool:
    from .moderacao import eh_moderador
    return r["status"] == "aprovada" or session.get("lojista") == r["lojista_id"] or eh_moderador()


@bp.get("/market/b/<int:bid>")
def publica(bid):
    db = get_db()
    r = db.execute("SELECT * FROM barracas WHERE id = ?", (bid,)).fetchone()
    if r is None or not _pode_ver(r):
        abort(404)
    if r["status"] == "aprovada" and session.get("lojista") != r["lojista_id"]:
        db.execute("UPDATE barracas SET visitas = visitas + 1 WHERE id = ?", (bid,))
        db.commit()
    b = _montar(r, com_itens=True)
    return render_template("lojista/publica.html", b=b)


@bp.get("/market/b/<int:bid>/whatsapp")
def contato(bid):
    """Conta o contato e abre o WhatsApp da loja. O app não faz pedido: a conversa é direto com a loja."""
    db = get_db()
    r = db.execute("SELECT * FROM barracas WHERE id = ?", (bid,)).fetchone()
    if r is None or r["status"] != "aprovada" or not r["whatsapp"]:
        abort(404)
    texto = f"Oi! Vi a {r['nome']} no aPPZeiros."
    db.execute("UPDATE barracas SET cliques = cliques + 1 WHERE id = ?", (bid,))
    db.commit()
    return redirect(f"https://wa.me/{r['whatsapp']}?text={quote(texto)}")


# ------------------------------------------------------------------ lugar da barraca no PP City
@bp.post("/lojista/barraca/<int:bid>/local")
@requer_lojista
def salvar_local(bid):
    """A loja toca no mapa onde fica a barraca. Barraca já no ar continua no ar; a moderação confere o lugar."""
    from .city import LIMITES as AREA
    r = _barraca_minha(bid)
    validar_formulario()
    if request.form.get("remover") == "sim":
        lat = lon = None
    else:
        try:
            lat, lon = float(request.form.get("lat")), float(request.form.get("lon"))
        except (TypeError, ValueError):
            abort(400)
        if not (AREA["lat"][0] <= lat <= AREA["lat"][1] and AREA["lon"][0] <= lon <= AREA["lon"][1]):
            abort(400)
    db = get_db()
    conferir = 0 if lat is None else 1
    db.execute("""UPDATE barracas SET lat = ?, lon = ?, atualizado_em = ?,
                      revisar = CASE WHEN status = 'aprovada' AND ? = 1 THEN 1 ELSE revisar END
                  WHERE id = ?""", (lat, lon, _agora(), conferir, bid))
    db.commit()
    destino = url_for("lojista.barraca", bid=r["id"]) + "#lugar"
    if request.accept_mimetypes.best == "application/json":
        return jsonify(ok=True, voltar=destino)
    flash("Lugar tirado do mapa." if lat is None else "Lugar da barraca salvo no mapa.")
    return redirect(destino)


def barraca_para_marcar(bid):
    """Usado pelo PP City quando a loja abre o mapa pra marcar a barraca (só a dona)."""
    if not bid or lojista_atual() is None:
        return None
    r = get_db().execute("SELECT * FROM barracas WHERE id = ? AND lojista_id = ?", (bid, lojista_atual()["id"])).fetchone()
    if r is None:
        return None
    return {"id": r["id"], "nome": r["nome"], "lat": r["lat"], "lon": r["lon"],
            "salvar": url_for("lojista.salvar_local", bid=r["id"]), "voltar": url_for("lojista.barraca", bid=r["id"]) + "#lugar"}


def pontos_no_mapa() -> list:
    """Barracas no ar com lugar marcado viram pinos verificados no PP City."""
    out = []
    for r in get_db().execute("SELECT * FROM barracas WHERE status = 'aprovada' AND lat IS NOT NULL AND lon IS NOT NULL"):
        cat = CATEGORIAS_POR_ID.get(r["categoria"], CATEGORIAS_POR_ID["outros"])
        itens = [i["nome"] for i in get_db().execute(
            "SELECT nome FROM barraca_itens WHERE barraca_id = ? AND esgotado = 0 ORDER BY destaque DESC, ordem, id LIMIT 3", (r["id"],))]
        out.append({"id": f"loja-{r['id']}", "nome": r["nome"], "tipo": "barraca", "emoji": cat["emoji"],
                    "tipo_nome": cat["nome"], "descricao": " • ".join(itens) or (r["onde"] or ""),
                    "itens": itens, "onde": r["onde"] or "",
                    "logo": url_for("lojista.logo", bid=r["id"]) if r["logo"] is not None else None,
                    "lat": r["lat"], "lon": r["lon"], "da_galera": False, "meu": False, "verificada": True,
                    "destaque": r["plano"] == "destaque",  # plano Destaque: pino maior com a logo
                    "url": url_for("lojista.publica", bid=r["id"]),
                    "whatsapp": url_for("lojista.contato", bid=r["id"]) if r["whatsapp"] else None,
                    "instagram": f"https://instagram.com/{r['instagram']}" if r["instagram"] else None})
    return out


@bp.get("/market/b/<int:bid>/logo")
def logo(bid):
    r = get_db().execute("SELECT * FROM barracas WHERE id = ?", (bid,)).fetchone()
    if r is None or r["logo"] is None or not _pode_ver(r):
        abort(404)
    return Response(r["logo"], mimetype="image/jpeg",
                    headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})


def no_ar(categoria: str = None, limite: int = None) -> list:
    """Barracas aprovadas pra vitrine (Destaque primeiro)."""
    filtros, params = ["status = 'aprovada'"], []
    if categoria:
        filtros.append("categoria = ?")
        params.append(categoria)
    sql = f"""SELECT * FROM barracas WHERE {' AND '.join(filtros)}
              ORDER BY CASE plano WHEN 'destaque' THEN 0 ELSE 1 END, decidido_em DESC, id DESC"""
    if limite:
        sql += f" LIMIT {int(limite)}"
    out = []
    for r in get_db().execute(sql, params):
        b = _montar(r, com_itens=True)
        b["url"] = url_for("lojista.publica", bid=r["id"])
        out.append(b)
    return out


# ------------------------------------------------------------------ moderação
def para_moderacao() -> list:
    rows = get_db().execute(
        """SELECT b.*, l.nome AS responsavel, l.email AS lojista_email FROM barracas b JOIN lojistas l ON l.id = b.lojista_id
           WHERE b.status = 'em_analise' OR (b.status = 'aprovada' AND b.revisar = 1) ORDER BY b.pago_em""").fetchall()
    return [{**_montar(r, com_itens=True), "responsavel": r["responsavel"], "lojista_email": r["lojista_email"]} for r in rows]
