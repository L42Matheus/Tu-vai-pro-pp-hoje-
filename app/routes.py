"""Telas do Tu vai pro PP hoje?"""
import uuid
from datetime import date

from flask import (Blueprint, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from markupsafe import escape

from . import core, data
from .db import get_db
from . import cartas
from .auth import esta_logado, requer_social
from .passe import tem_passe

bp = Blueprint("main", __name__)

PERFIS_POR_ID = {p["id"]: p for p in data.PERFIS}
ENQUETES_POR_ID = {e["id"]: e for e in data.ENQUETES}
MISSOES_POR_ID = {m["id"]: m for m in data.MISSOES}


# ------------------------------------------------------------------ usuário anônimo
@bp.before_app_request
def carregar_usuario():
    if request.endpoint in (None, "static", "main.saude", "passe.webhook_mp"):
        return
    db = get_db()
    uid = session.get("uid")
    usuario = db.execute("SELECT * FROM usuarios WHERE id = ?", (uid,)).fetchone() if uid else None
    if usuario is None:
        uid = uuid.uuid4().hex
        db.execute("INSERT INTO usuarios (id, total_dias) VALUES (?, ?)", (uid, data.TOTAL_DIAS_PADRAO))
        db.execute(
            "INSERT INTO correios (user_id, perfil_id, mensagem, direcao, status) VALUES (?, ?, ?, 'recebido', 'pendente')",
            (uid, data.CORREIO_BOAS_VINDAS["perfil_id"], data.CORREIO_BOAS_VINDAS["mensagem"]),
        )
        db.commit()
        session.permanent = True
        session["uid"] = uid
        usuario = db.execute("SELECT * FROM usuarios WHERE id = ?", (uid,)).fetchone()
    g.uid = uid
    g.usuario = usuario


@bp.app_context_processor
def contexto_global():
    pendentes = 0
    if "uid" in g:
        pendentes = get_db().execute(
            "SELECT COUNT(*) FROM correios WHERE user_id = ? AND direcao = 'recebido' AND status = 'pendente'",
            (g.uid,)).fetchone()[0]
        if esta_logado():
            pendentes += cartas.contagem_avisos(g.uid)
    return {"edicao": data.EDICAO, "correios_pendentes": pendentes}


# ------------------------------------------------------------------ helpers
def _presencas():
    rows = get_db().execute("SELECT dia FROM presencas WHERE user_id = ? ORDER BY dia", (g.uid,))
    return [r["dia"] for r in rows]


def _resumo_contador():
    dias = _presencas()
    total = g.usuario["total_dias"]
    qtd = len(dias)
    return {
        "dias": set(dias), "qtd": qtd, "total": total,
        "titulo": core.titulo(qtd, total),
        "proxima": core.proxima_conquista(qtd, total),
        "conquistas": core.tabela_conquistas(qtd, total),
        "recompensas": core.recompensas(qtd, total),
        "pct": round(100 * qtd / total) if total else 0,
    }


def _enquete_hoje_id():
    return f"pp-hoje-{date.today().isoformat()}"


def _resultado(enquete_id, opcoes, base):
    db = get_db()
    votos = list(base)
    for r in db.execute("SELECT opcao, COUNT(*) n FROM votos WHERE enquete_id = ? GROUP BY opcao", (enquete_id,)):
        if 0 <= r["opcao"] < len(votos):
            votos[r["opcao"]] += r["n"]
    meu = db.execute("SELECT opcao FROM votos WHERE user_id = ? AND enquete_id = ?",
                     (g.uid, enquete_id)).fetchone()
    total = sum(votos) or 1
    return {
        "id": enquete_id,
        "opcoes": [{"texto": t, "votos": v, "pct": round(100 * v / total)} for t, v in zip(opcoes, votos)],
        "meu_voto": meu["opcao"] if meu else None,
    }


def _meus_interesses():
    rows = get_db().execute("SELECT interesse FROM interesses WHERE user_id = ?", (g.uid,))
    marcados = {r["interesse"] for r in rows}
    return [i for i in data.INTERESSES if i in marcados]


def _voltar(padrao):
    destino = request.form.get("voltar", "")
    return redirect(destino if destino.startswith("/") and not destino.startswith("//") else url_for(padrao))


# ------------------------------------------------------------------ início
@bp.get("/")
def inicio():
    hoje = data.ENQUETE_HOJE
    return render_template(
        "inicio.html",
        contador=_resumo_contador(),
        enquete=_resultado(_enquete_hoje_id(), hoje["opcoes"], hoje["base"]),
        pergunta=hoje["pergunta"],
        meme=data.MEMES[date.today().toordinal() % len(data.MEMES)],
    )


# ------------------------------------------------------------------ Meu São João
@bp.get("/meu-sao-joao")
def meu_sao_joao():
    return render_template("meu_sao_joao.html", c=_resumo_contador())


@bp.post("/meu-sao-joao/dia/<int:dia>")
def alternar_dia(dia):
    if not 1 <= dia <= g.usuario["total_dias"]:
        abort(400)
    db = get_db()
    apagou = db.execute("DELETE FROM presencas WHERE user_id = ? AND dia = ?", (g.uid, dia)).rowcount
    if not apagou:
        db.execute("INSERT INTO presencas (user_id, dia) VALUES (?, ?)", (g.uid, dia))
    db.commit()
    return redirect(url_for("main.meu_sao_joao"))


@bp.post("/meu-sao-joao/config")
def configurar():
    nome = (request.form.get("nome") or "").strip()[:30] or "Forrozeiro(a)"
    try:
        total = min(max(int(request.form.get("total_dias", 30)), 1), 60)
    except ValueError:
        total = data.TOTAL_DIAS_PADRAO
    db = get_db()
    db.execute("UPDATE usuarios SET nome = ?, total_dias = ? WHERE id = ?", (nome, total, g.uid))
    db.execute("DELETE FROM presencas WHERE user_id = ? AND dia > ?", (g.uid, total))
    db.commit()
    flash("Perfil atualizado!")
    return redirect(url_for("main.meu_sao_joao"))


@bp.get("/meu-sao-joao/cartao.svg")
def cartao():
    c = _resumo_contador()
    svg = render_template("cartao.svg", c=c, nome=escape(g.usuario["nome"]), passe=tem_passe())
    return Response(svg, mimetype="image/svg+xml")


# ------------------------------------------------------------------ Correio elegante
@bp.get("/correio")
def correio():
    rows = get_db().execute(
        "SELECT * FROM correios WHERE user_id = ? ORDER BY id DESC", (g.uid,)).fetchall()
    itens = [{**dict(r), "perfil": PERFIS_POR_ID.get(r["perfil_id"])} for r in rows]
    logado = esta_logado()
    reais = cartas.resumo(g.uid) if logado else {"recebidas": [], "enviadas": [], "conversas": []}
    return render_template(
        "correio.html", perfis=data.PERFIS, mensagens=data.MENSAGENS_PRONTAS,
        recebidos=[i for i in itens if i["direcao"] == "recebido"],
        enviados=[i for i in itens if i["direcao"] == "enviado"],
        pessoas=cartas.pessoas_reais(g.uid) if logado else [],
        reais=reais, para=request.args.get("para", ""),
    )


@bp.post("/correio/enviar")
@requer_social
def enviar_correio():
    mensagem = (request.form.get("mensagem_livre") or "").strip() or (request.form.get("mensagem") or "").strip()
    destino = request.form.get("destino") or f"d:{request.form.get('perfil_id', '')}"
    if destino.startswith("u:"):
        try:
            resultado = cartas.enviar(g.uid, destino[2:], mensagem)
        except cartas.ErroCarta as e:
            flash(str(e))
            return redirect(url_for("main.correio"))
        flash("Era recíproco: deu match! A conversa tá liberada." if resultado == "match"
              else "Correio enviado! Se a pessoa retribuir, vocês podem conversar.")
        return redirect(url_for("main.correio"))
    try:
        perfil = PERFIS_POR_ID.get(int(destino[2:]))
    except ValueError:
        perfil = None
    if perfil is None or not mensagem:
        flash("Escolhe alguém e uma mensagem.")
        return redirect(url_for("main.correio"))
    # Simulação: perfis fictícios retribuem de forma determinística
    status = "match" if perfil["retribui"] else "aguardando"
    db = get_db()
    db.execute("INSERT INTO correios (user_id, perfil_id, mensagem, direcao, status) VALUES (?, ?, ?, 'enviado', ?)",
               (g.uid, perfil["id"], mensagem[:280], status))
    db.commit()
    flash(f"Deu match com {perfil['nome']}! Conversa liberada." if status == "match"
          else f"Correio enviado para {perfil['nome']}. Agora é esperar!")
    return redirect(url_for("main.correio"))


@bp.post("/correio/<int:correio_id>/responder")
def responder_correio(correio_id):
    acao = request.form.get("acao")
    if acao not in ("retribuir", "recusar"):
        abort(400)
    if acao == "retribuir":
        bloqueio = requer_social(lambda: None)()
        if bloqueio is not None:
            return bloqueio
    db = get_db()
    novo = "match" if acao == "retribuir" else "recusado"
    alterou = db.execute(
        "UPDATE correios SET status = ? WHERE id = ? AND user_id = ? AND direcao = 'recebido' AND status = 'pendente'",
        (novo, correio_id, g.uid)).rowcount
    db.commit()
    if not alterou:
        abort(404)
    flash("Interesse mútuo! A conversa foi liberada." if novo == "match" else "Correio recusado com educação.")
    return redirect(url_for("main.correio"))


# ------------------------------------------------------------------ Bora junto?
@bp.get("/bora-junto")
def bora_junto():
    grupos = get_db().execute(
        """SELECT gr.*, gr.base_participantes + COUNT(m.user_id) AS participantes,
                  MAX(m.user_id = ?) AS sou_membro
           FROM grupos gr LEFT JOIN grupo_membros m ON m.grupo_id = gr.id
           GROUP BY gr.id ORDER BY gr.patrocinado DESC, participantes DESC""", (g.uid,)).fetchall()
    return render_template("bora_junto.html", grupos=grupos)


@bp.post("/bora-junto/<int:grupo_id>/entrar")
@requer_social
def entrar_grupo(grupo_id):
    db = get_db()
    if db.execute("SELECT 1 FROM grupos WHERE id = ?", (grupo_id,)).fetchone() is None:
        abort(404)
    saiu = db.execute("DELETE FROM grupo_membros WHERE user_id = ? AND grupo_id = ?", (g.uid, grupo_id)).rowcount
    if not saiu:
        db.execute("INSERT INTO grupo_membros (user_id, grupo_id) VALUES (?, ?)", (g.uid, grupo_id))
    db.commit()
    return redirect(url_for("main.bora_junto"))


@bp.post("/bora-junto/criar")
@requer_social
def criar_grupo():
    nome = (request.form.get("nome") or "").strip()[:60]
    descricao = (request.form.get("descricao") or "").strip()[:140]
    if not nome:
        flash("Dá um nome pro grupo.")
        return redirect(url_for("main.bora_junto"))
    db = get_db()
    cur = db.execute("INSERT INTO grupos (nome, descricao, criador) VALUES (?, ?, ?)",
                     (nome, descricao or "Bora junto!", g.uid))
    db.execute("INSERT INTO grupo_membros (user_id, grupo_id) VALUES (?, ?)", (g.uid, cur.lastrowid))
    db.commit()
    flash("Grupo criado! Chama a galera.")
    return redirect(url_for("main.bora_junto"))


# ------------------------------------------------------------------ Meu par de forró
@bp.get("/meu-par")
def meu_par():
    meus = _meus_interesses()
    pares = sorted(
        ({**p, "comuns": core.interesses_em_comum(meus, p["interesses"]),
          "compat": core.compatibilidade(meus, p["interesses"])} for p in data.PERFIS),
        key=lambda p: -p["compat"])
    return render_template("meu_par.html", interesses=data.INTERESSES, meus=meus,
                           pares=[p for p in pares if p["comuns"]])


@bp.post("/meu-par/interesses")
def salvar_interesses():
    escolhidos = [i for i in request.form.getlist("interesse") if i in data.INTERESSES]
    db = get_db()
    db.execute("DELETE FROM interesses WHERE user_id = ?", (g.uid,))
    db.executemany("INSERT INTO interesses (user_id, interesse) VALUES (?, ?)", [(g.uid, i) for i in escolhidos])
    db.commit()
    return redirect(url_for("main.meu_par"))


# ------------------------------------------------------------------ Passaporte junino
@bp.get("/passaporte")
def passaporte():
    feitas = {r["missao_id"] for r in get_db().execute(
        "SELECT missao_id FROM missoes_feitas WHERE user_id = ?", (g.uid,))}
    pontos = core.pontos_passaporte(data.MISSOES, feitas)
    return render_template(
        "passaporte.html", missoes=data.MISSOES, feitas=feitas, pontos=pontos,
        proxima=core.proxima_recompensa_passaporte(pontos, data.RECOMPENSAS_PASSAPORTE),
        recompensas=data.RECOMPENSAS_PASSAPORTE, circuitos=data.CIRCUITOS)


@bp.post("/passaporte/<missao_id>")
def checkin(missao_id):
    if missao_id not in MISSOES_POR_ID:
        abort(404)
    db = get_db()
    desfez = db.execute("DELETE FROM missoes_feitas WHERE user_id = ? AND missao_id = ?", (g.uid, missao_id)).rowcount
    if not desfez:
        db.execute("INSERT INTO missoes_feitas (user_id, missao_id) VALUES (?, ?)", (g.uid, missao_id))
        flash(f"Check-in feito! +{MISSOES_POR_ID[missao_id]['pontos']} pontos")
    db.commit()
    return redirect(url_for("main.passaporte"))


# ------------------------------------------------------------------ Resenha do PP
@bp.get("/resenha")
def resenha():
    curtidas = {r["meme_id"] for r in get_db().execute(
        "SELECT meme_id FROM curtidas WHERE user_id = ?", (g.uid,))}
    memes = [{**m, "curtido": m["id"] in curtidas, "total": m["curtidas"] + (m["id"] in curtidas)}
             for m in data.MEMES]
    hoje = data.ENQUETE_HOJE
    enquetes = [{"pergunta": hoje["pergunta"], **_resultado(_enquete_hoje_id(), hoje["opcoes"], hoje["base"])}]
    enquetes += [{"pergunta": e["pergunta"], **_resultado(e["id"], e["opcoes"], e["base"])} for e in data.ENQUETES]
    return render_template("resenha.html", memes=memes, enquetes=enquetes)


@bp.post("/resenha/meme/<int:meme_id>/curtir")
def curtir(meme_id):
    if meme_id not in {m["id"] for m in data.MEMES}:
        abort(404)
    db = get_db()
    if not db.execute("DELETE FROM curtidas WHERE user_id = ? AND meme_id = ?", (g.uid, meme_id)).rowcount:
        db.execute("INSERT INTO curtidas (user_id, meme_id) VALUES (?, ?)", (g.uid, meme_id))
    db.commit()
    return redirect(url_for("main.resenha") + f"#meme-{meme_id}")


@bp.post("/resenha/enquete/<enquete_id>/votar")
def votar(enquete_id):
    if enquete_id == _enquete_hoje_id():
        opcoes = data.ENQUETE_HOJE["opcoes"]
    elif enquete_id in ENQUETES_POR_ID:
        opcoes = ENQUETES_POR_ID[enquete_id]["opcoes"]
    else:
        abort(404)
    opcao = request.form.get("opcao", type=int)
    if opcao is None or not 0 <= opcao < len(opcoes):
        abort(400)
    db = get_db()
    db.execute("INSERT OR REPLACE INTO votos (user_id, enquete_id, opcao) VALUES (?, ?, ?)", (g.uid, enquete_id, opcao))
    db.commit()
    return _voltar("main.resenha")


# ------------------------------------------------------------------ Bora, guia!
@bp.get("/guia")
def guia():
    orcamento = request.args.get("orcamento", type=int)
    inicio = request.args.get("inicio", default=14, type=float)
    interesses = [i for i in request.args.getlist("interesse") if i in data.INTERESSES_GUIA]
    roteiro = None
    if orcamento is not None:
        orcamento = min(max(orcamento, 0), 5000)
        roteiro = core.montar_roteiro(orcamento, interesses, data.SLOTS_GUIA, inicio)
    return render_template("guia.html", orcamento=orcamento, inicio=inicio, interesses=interesses,
                           opcoes_interesse=data.INTERESSES_GUIA, roteiro=roteiro)


@bp.get("/explorar")
def mais():
    return render_template("mais.html")


@bp.get("/status")
def status():
    return render_template("status.html")


@bp.get("/saude")
def saude():
    return {"ok": True}
