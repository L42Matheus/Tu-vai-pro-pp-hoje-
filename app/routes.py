"""Telas do PPzeiros."""
import json
import uuid

from flask import (Blueprint, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from markupsafe import escape

from . import core, data, enquetes, presencas
from .db import TURMA_DA_COMUNIDADE_SQL, get_db
from . import cartas, feed, market, pedidos_correio
from .auth import EMAIL_RE, IDADE_MINIMA_SOCIAL, demo_disponivel, esta_logado, idade, requer_login, requer_social
from .passe import iniciar_pix_correio, provedor, tem_passe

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
    if usuario is not None:
        from .contas_email import assinatura_senha
        # a conta pode ter mais de um jeito de entrar (Google e e-mail): confere o que abriu esta sessão
        provedor = session.get("provedor")
        identidade = db.execute(
            """SELECT i.provedor, c.senha_hash FROM identidades i LEFT JOIN contas_email c
               ON i.provedor = 'email' AND i.sub = c.email WHERE i.user_id = ?"""
            + (" AND i.provedor = ?" if provedor else "") + " ORDER BY i.criado_em LIMIT 1",
            (uid, provedor) if provedor else (uid,)).fetchone()
        sessao_invalida = identidade and (
            (identidade["provedor"] == "demo" and not demo_disponivel())
            or (identidade["provedor"] == "email" and (
                not identidade["senha_hash"] or session.get("versao_senha") != assinatura_senha(identidade["senha_hash"])
            ))
        )
        if usuario["banido_em"] or sessao_invalida:
            session.clear()
            usuario = None
    if usuario is None:
        # visitante: só olha (programação, prévia do mapa...). Nada vai pro banco até criar a conta;
        # o id fica só na sessão (rascunho da Resenha, prazo da prévia do mapa).
        uid = session.get("uid") or uuid.uuid4().hex
        session.permanent = True
        session["uid"] = uid
        usuario = Visitante(id=uid)
    g.uid = uid
    g.usuario = usuario


class Visitante(dict):
    """Perfil de quem ainda não entrou: os valores padrão de um usuário, sem linha no banco."""
    PADRAO = {"nome": "Forrozeiro(a)", "total_dias": data.TOTAL_DIAS_PADRAO, "objetivos": "[]", "meu_par_ativo": 0}

    def __init__(self, **campos):
        super().__init__({**self.PADRAO, **campos})

    def __missing__(self, chave):
        return None


@bp.app_context_processor
def contexto_global():
    # só conta correios e mensagens de pessoas reais (o exemplo de boas-vindas não entra)
    pendentes = 0
    if "uid" in g and esta_logado():
        from . import turmas
        pendentes = (cartas.contagem_avisos(g.uid) + turmas.pedidos_para_mim(g.uid)
                     + sum(turmas.mencoes_para_mim().values()))
    ativo = bool("uid" in g and esta_logado() and cartas.par_ativo(g.uid))
    return {"edicao": data.EDICAO, "correios_pendentes": pendentes, "meu_par_ativo": ativo}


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
        "pct": round(100 * qtd / total) if total else 0,
    }


def _resultado(enquete_id, opcoes):
    db = get_db()
    votos = [0] * len(opcoes)
    for r in db.execute("SELECT opcao, COUNT(*) n FROM votos WHERE enquete_id = ? GROUP BY opcao", (enquete_id,)):
        if 0 <= r["opcao"] < len(votos):
            votos[r["opcao"]] += r["n"]
    meu = db.execute("SELECT opcao FROM votos WHERE user_id = ? AND enquete_id = ?",
                     (g.uid, enquete_id)).fetchone()
    total = sum(votos)
    return {
        "id": enquete_id,
        "opcoes": [{"texto": t, "votos": v, "pct": round(100 * v / total) if total else 0} for t, v in zip(opcoes, votos)],
        "meu_voto": meu["opcao"] if meu else None,
        "total": total,
    }


def _meus_interesses():
    rows = get_db().execute("SELECT interesse FROM interesses WHERE user_id = ?", (g.uid,))
    marcados = {r["interesse"] for r in rows}
    return [i for i in data.INTERESSES if i in marcados]


def _voltar(padrao):
    destino = request.form.get("voltar", "")
    return redirect(destino if destino.startswith("/") and not destino.startswith("//") else url_for(padrao))


# ------------------------------------------------------------------ início
def _empilhar_pequenos(posts, limite=3) -> list:
    """Carrossel da Resenha: post com foto ocupa um espaço; dois posts só de texto dividem um espaço."""
    espacos = []
    aberta = None  # dupla de texto esperando o segundo post (mesmo que venha uma foto no meio)
    for p in posts:
        if p["tem_foto"]:
            espacos.append({"pilha": False, "posts": [p]})
        elif aberta is not None:
            aberta["posts"].append(p)
            aberta = None
        else:
            aberta = {"pilha": True, "posts": [p]}
            espacos.append(aberta)
    return espacos[:limite]


@bp.get("/")
def inicio():
    ativa = enquetes.ativa()
    comparecem = enquetes.participantes(ativa)
    db = get_db()
    resenha_posts = _empilhar_pequenos(feed.listar(publico=not feed.feed_liberado())[:6])
    primeiro_dia = data.PROGRAMACAO[0]
    return render_template(
        "inicio.html",
        saudacao=_saudacao(),
        contador=_resumo_contador(),
        enquete=_resultado(enquetes.chave(ativa), enquetes.opcoes(ativa)) if ativa else None,
        evento=ativa,
        quem_vai=_quem_vai(comparecem),
        vao_ao_show=len(comparecem),
        resenha_posts=resenha_posts,
        market_lojas=market.destaques_home(),
        turmas_abertas=db.execute(
            f"SELECT COUNT(*) FROM grupos gr WHERE gr.privado = 0 AND (? = 0 OR {TURMA_DA_COMUNIDADE_SQL})",
            (int(esta_logado()),),
        ).fetchone()[0],
        destaque_programacao=f"{primeiro_dia['dia']} {primeiro_dia['atracoes'][0][0]} • {primeiro_dia['atracoes'][0][1]}",
    )


def _saudacao() -> str:
    """Bom dia / Boa tarde / Boa noite no horário de Campina Grande (UTC-3)."""
    from datetime import datetime, timedelta, timezone
    hora = datetime.now(timezone(timedelta(hours=-3))).hour
    momento = "Bom dia" if 5 <= hora < 12 else "Boa tarde" if 12 <= hora < 18 else "Boa noite"
    nome = g.usuario["nome"] if esta_logado() and g.usuario["nome"] != "Forrozeiro(a)" else "PPzeiro(a)"
    return f"{momento}, {nome.split(' ')[0]}!"


def _quem_vai(comparecem):
    if not comparecem or not esta_logado() or not tem_passe():
        return []
    return [p for p in cartas.pessoas_reais(g.uid) if p["id"] in comparecem][:12]


@bp.get("/bem-vindo")
def bem_vindo():
    """Tela de apresentação: aparece na primeira vez que a pessoa abre o app."""
    return render_template("bem_vindo.html", tour=False)


@bp.get("/tour")
def tour():
    """Tour pelo app (depois de pagar o Passe): as mesmas telas da apresentação, com atalho pra cada recurso."""
    return render_template("bem_vindo.html", tour=True, nome=g.usuario["nome"] if esta_logado() else None)


@bp.get("/conexoes")
def conexoes():
    from .turmas import mencoes_para_mim

    logado = esta_logado()
    db = get_db()
    reais = cartas.resumo(g.uid) if logado else {"recebidas": [], "enviadas": [], "conversas": []}
    turmas = db.execute(
        f"""SELECT gr.id, gr.nome, gr.quando, gr.onde,
                  (SELECT COUNT(*) FROM grupo_membros x WHERE x.grupo_id = gr.id) AS membros
           FROM grupos gr JOIN grupo_membros m ON m.grupo_id = gr.id
           WHERE m.user_id = ? AND {TURMA_DA_COMUNIDADE_SQL}
           ORDER BY gr.id DESC""", (g.uid,)).fetchall() if logado else []
    # quantas pessoas visíveis procuram cada coisa (o que já passou ou deu match não conta)
    pessoas = cartas.pessoas_reais(g.uid)
    if logado:
        fora = {r["alvo"] for r in db.execute("SELECT alvo FROM par_dispensados WHERE user_id = ?", (g.uid,))}
        fora |= {r["para_user"] for r in db.execute("SELECT para_user FROM par_interesses WHERE de_user = ?", (g.uid,))}
        pessoas = [p for p in pessoas if p["id"] not in fora]
    por_objetivo = {o[0]: sum(1 for p in pessoas if o[0] in [x["id"] for x in p["objetivos"]]) for o in cartas.OBJETIVOS}
    mencoes = mencoes_para_mim() if logado else {}
    pendentes = len(reais["recebidas"])
    atividade = [
        {"tipo": "privada", "dados": conversa, "avisos": conversa["nao_lidas"],
         "nova": not conversa["ultima"]}
        for conversa in reais["conversas"]
    ] + [
        {"tipo": "turma", "dados": turma, "avisos": mencoes.get(turma["id"], 0), "nova": False}
        for turma in turmas
    ]
    if pendentes:
        atividade.append({"tipo": "correio", "avisos": pendentes, "nova": False})
    atividade.sort(key=lambda item: bool(item["avisos"] or item["nova"]), reverse=True)
    return render_template("conexoes.html", atividade=atividade, todas=request.args.get("conversas") == "todas",
                           pendentes=pendentes, objetivos=cartas.OBJETIVOS, por_objetivo=por_objetivo,
                           total_pessoas=len(pessoas), enviados=len(reais["enviadas"]))


@bp.get("/programacao")
def programacao():
    return render_template("programacao.html", programacao=data.PROGRAMACAO)


# ------------------------------------------------------------------ Meu São João
@bp.get("/meu-sao-joao")
def meu_sao_joao():
    contador = _resumo_contador()
    return render_template("meu_sao_joao.html", c=contador,
                           limite_visitante=presencas.LIMITE_VISITANTE,
                           limite_atingido=presencas.limite_visitante_atingido(
                               contador["qtd"], liberado=tem_passe()))


@bp.post("/meu-sao-joao/dia/<int:dia>")
@requer_login
def alternar_dia(dia):
    if not 1 <= dia <= g.usuario["total_dias"]:
        abort(400)
    resultado = presencas.alternar(g.uid, dia, liberado=tem_passe())
    if resultado == "bloqueada" or (
        resultado == "limite_atingido" and not session.get("convite_passe_calendario")
    ):
        session["convite_passe_calendario"] = True
        return redirect(url_for("passe.pagina", origem="calendario"), code=303)
    return redirect(url_for("main.meu_sao_joao"))


@bp.post("/meu-sao-joao/config")
@requer_login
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
        pix_pendentes=pedidos_correio.pendentes(g.uid) if logado else [],
        reais=reais, para=request.args.get("para", ""),
    )


@bp.post("/correio/enviar")
@requer_social
def enviar_correio():
    mensagem = (request.form.get("mensagem_livre") or "").strip() or (request.form.get("mensagem") or "").strip()
    destino = request.form.get("destino") or f"d:{request.form.get('perfil_id', '')}"
    voltar = request.form.get("voltar", "")
    voltar = voltar if voltar.startswith("/") and not voltar.startswith("//") else url_for("main.correio")
    if destino.startswith("u:"):
        try:
            pag_id = pedidos_correio.reservar(g.uid, destino[2:], mensagem[:280], provedor().nome,
                                               g.usuario["email"], request.form.get("usar_credito") == "sim")
        except cartas.ErroCarta as e:
            flash(str(e))
            return redirect(voltar)
        return iniciar_pix_correio(pag_id)
    # Perfis de demonstração não recebem correio: ninguém paga pra conversar com perfil fictício.
    flash("Perfis de demonstração não recebem correio. Escolhe alguém de verdade na lista!")
    return redirect(url_for("main.correio"))


@bp.post("/correio/<int:correio_id>/responder")
@requer_login
def responder_correio(correio_id):
    """Correio de demonstração: só dá pra dispensar (não existe pessoa por trás)."""
    if request.form.get("acao") not in ("recusar", "entendi"):
        abort(400)
    db = get_db()
    novo = "recusado"
    alterou = db.execute(
        "UPDATE correios SET status = ? WHERE id = ? AND user_id = ? AND direcao = 'recebido' AND status = 'pendente'",
        (novo, correio_id, g.uid)).rowcount
    db.commit()
    if not alterou:
        abort(404)
    flash("Beleza! Quando alguém de verdade te mandar um correio, ele aparece aqui.")
    return redirect(url_for("main.correio"))


# ------------------------------------------------------------------ Meu par de forró
@bp.get("/meu-par")
def meu_par():
    meus = _meus_interesses()
    logado = esta_logado()
    ativo = logado and cartas.par_ativo(g.uid)
    meus_obj = [o["id"] for o in cartas.objetivos_de(g.usuario["objetivos"])]
    # idade e cidade não são filtro: aparecem como informação do perfil de cada pessoa
    filtros = {
        "objetivo": request.args.get("objetivo", "") if request.args.get("objetivo") in cartas.OBJETIVOS_POR_ID else "",
        "idade_min": None, "idade_max": None, "cidade": "",
    }
    db = get_db()
    reais = cartas.pessoas_reais(g.uid)
    dispensados, enviados, com_match = set(), set(), set()
    if logado:
        dispensados = {r["alvo"] for r in db.execute("SELECT alvo FROM par_dispensados WHERE user_id = ?", (g.uid,))}
        enviados = {r["para_user"] for r in db.execute("SELECT para_user FROM par_interesses WHERE de_user = ?", (g.uid,))}
        for r in db.execute("SELECT de_user, para_user FROM cartas WHERE status = 'match' AND (de_user = ? OR para_user = ?)",
                            (g.uid, g.uid)):
            com_match.add(r["para_user"] if r["de_user"] == g.uid else r["de_user"])
    if reais:
        marcas = {}
        ids = [p["id"] for p in reais]
        q = f"SELECT user_id, interesse FROM interesses WHERE user_id IN ({','.join('?' * len(ids))})"
        for row in db.execute(q, ids):
            marcas.setdefault(row["user_id"], []).append(row["interesse"])
        reais = [{**p, "interesses": marcas.get(p["id"], [])} for p in reais]

    def passa(p):
        if p["id"] in dispensados:
            return False
        if filtros["objetivo"] and filtros["objetivo"] not in [o["id"] for o in p["objetivos"]]:
            return False
        if filtros["idade_min"] and p["idade"] < filtros["idade_min"]:
            return False
        if filtros["idade_max"] and p["idade"] > filtros["idade_max"]:
            return False
        if filtros["cidade"] and filtros["cidade"].lower() not in (p["cidade"] or "").lower():
            return False
        return True

    pares = []
    for p in reais:
        if not passa(p):
            continue
        objetivos_comuns = [o for o in p["objetivos"] if o["id"] in meus_obj]
        pares.append({**p, "comuns": core.interesses_em_comum(meus, p["interesses"]),
                      "compat": core.compatibilidade(meus, p["interesses"]), "objetivos_comuns": objetivos_comuns,
                      "enviado": p["id"] in enviados, "match": p["id"] in com_match})
    pares.sort(key=lambda p: (-len(p["objetivos_comuns"]), -p["compat"]))
    # fila: uma pessoa por vez; quem eu já curti, mandei correio ou dei match não volta
    fila = [p for p in pares if not p["enviado"] and not p["match"]]
    atual = fila[0] if fila else None
    db_ = get_db()
    curtidas_enviadas = len(enviados - com_match) if logado else 0
    pulados = db_.execute("SELECT COUNT(*) FROM par_dispensados WHERE user_id = ?", (g.uid,)).fetchone()[0] if logado else 0
    perfis_demo = data.PERFIS
    if filtros["objetivo"] == "xodo":
        perfis_demo = [p for p in perfis_demo if "Encontrar um xodó" in p["interesses"]]
    demo = sorted(({**p, "comuns": core.interesses_em_comum(meus, p["interesses"]),
                    "compat": core.compatibilidade(meus, p["interesses"])} for p in perfis_demo),
                  key=lambda p: -p["compat"])
    vai_hoje = enquetes.participantes(enquetes.ativa())
    modo = "lista" if request.args.get("modo") == "lista" else "fila"
    from . import verificacao
    verif = verificacao.situacao(g.uid) if logado else {"status": "nenhuma", "motivo": None}
    erro_ativar = {"objetivo": "Escolhe pelo menos uma coisa que tu procura.",
                   "regras": "Pra aparecer no Meu par, aceita as regras da comunidade."}.get(request.args.get("erro"))
    return render_template("meu_par.html", erro_ativar=erro_ativar, verif=verif, tem_foto=bool(g.usuario["foto"]), interesses=data.INTERESSES, meus=meus, reais=pares, pares=demo,
                           ativo=ativo, objetivos=cartas.OBJETIVOS, meus_obj=meus_obj, filtros=filtros,
                           filtrando=any(filtros.values()), atual=atual, na_fila=len(fila), fila=fila,
                           curtidas_enviadas=curtidas_enviadas, pulados=pulados, mensagens=data.MENSAGENS_PRONTAS,
                           vai_hoje=vai_hoje, modo=modo)


@bp.post("/meu-par/ativar")
@requer_social
def ativar_meu_par():
    from . import verificacao
    if not verificacao.verificado(g.uid):
        return redirect(url_for("verificacao.pagina"))
    escolhidos = [o for o in request.form.getlist("objetivo") if o in cartas.OBJETIVOS_POR_ID]
    if not escolhidos:
        return redirect(url_for("main.meu_par", erro="objetivo") + "#ativar")
    db = get_db()
    if not cartas.par_ativo(g.uid) and request.form.get("aceite") != "sim":
        return redirect(url_for("main.meu_par", erro="regras") + "#ativar")
    db.execute("""UPDATE usuarios SET meu_par_ativo = 1, objetivos = ?,
                  regras_aceitas_em = COALESCE(regras_aceitas_em, CURRENT_TIMESTAMP) WHERE id = ?""",
               (json.dumps(escolhidos), g.uid))
    db.commit()
    flash("Pronto! Tu aparece no Meu par e no correio.")
    return redirect(url_for("main.meu_par"))


@bp.post("/meu-par/desativar")
@requer_login
def desativar_meu_par():
    if not esta_logado():
        abort(404)
    db = get_db()
    db.execute("UPDATE usuarios SET meu_par_ativo = 0 WHERE id = ?", (g.uid,))
    db.commit()
    flash("Tu saiu do Meu par. Ninguém novo te encontra, mas tuas conversas continuam.")
    return redirect(url_for("main.meu_par"))


@bp.post("/meu-par/<uid>/interesse")
@requer_social
def tenho_interesse(uid):
    try:
        resultado, cid = cartas.demonstrar_interesse(g.uid, uid)
    except cartas.ErroCarta as e:
        flash(str(e))
        return redirect(url_for("main.meu_par"))
    if resultado == "match":
        flash("💛 Deu match! A conversa tá em Conexões.")
        return redirect(url_for("main.conexoes") + "#conversas")
    flash("🎶 Tu puxou pro forró! Se a pessoa também te puxar, dá match.")
    return redirect(_voltar_meu_par())


@bp.post("/meu-par/<uid>/dispensar")
@requer_login
def dispensar(uid):
    if not esta_logado():
        abort(404)
    db = get_db()
    db.execute("INSERT OR IGNORE INTO par_dispensados (user_id, alvo) VALUES (?, ?)", (g.uid, uid))
    db.commit()
    return redirect(_voltar_meu_par())


@bp.post("/meu-par/rever")
@requer_login
def rever_pulados():
    if not esta_logado():
        abort(404)
    db = get_db()
    db.execute("DELETE FROM par_dispensados WHERE user_id = ?", (g.uid,))
    db.commit()
    return redirect(url_for("main.meu_par"))


def _voltar_meu_par() -> str:
    """Volta pra fila (ou lista) mantendo o filtro de objetivo."""
    objetivo = request.form.get("objetivo")
    modo = request.form.get("modo")
    return url_for("main.meu_par", objetivo=objetivo if objetivo in cartas.OBJETIVOS_POR_ID else None,
                   modo="lista" if modo == "lista" else None)


@bp.post("/meu-par/interesses")
@requer_login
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
    if not data.PASSAPORTE_ATIVO:
        return redirect(url_for("main.mais"))
    feitas = {r["missao_id"] for r in get_db().execute(
        "SELECT missao_id FROM missoes_feitas WHERE user_id = ?", (g.uid,))}
    pontos = core.pontos_passaporte(data.MISSOES, feitas)
    return render_template(
        "passaporte.html", missoes=data.MISSOES, feitas=feitas, pontos=pontos,
        proxima=core.proxima_recompensa_passaporte(pontos, data.RECOMPENSAS_PASSAPORTE),
        recompensas=data.RECOMPENSAS_PASSAPORTE, circuitos=data.CIRCUITOS)


@bp.post("/passaporte/<missao_id>")
@requer_login
def checkin(missao_id):
    if not data.PASSAPORTE_ATIVO or missao_id not in MISSOES_POR_ID:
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
    filtro = request.args.get("filtro", "recentes")
    if filtro not in ("recentes", "curtidos", *feed.TIPOS_POR_ID):
        filtro = "recentes"
    liberado = feed.feed_liberado()
    rascunho = session.get("rascunho_resenha", {})
    tipo_padrao = filtro if filtro in feed.TIPOS_POR_ID else "agora"
    return render_template("resenha.html", posts=feed.listar(filtro, publico=not liberado), liberado=liberado,
                           texto_inicial=rascunho.get("texto", ""),
                           filtro=filtro, tipos=feed.TIPOS, opcoes_reacao=feed.REACOES,
                           limite_legenda=feed.LIMITE_LEGENDA, limite_texto=feed.LIMITE_TEXTO,
                           limite_denuncias=feed.DENUNCIAS_PARA_OCULTAR,
                           tipo_inicial=rascunho.get("tipo") or request.args.get("tipo", tipo_padrao))


@bp.get("/resenha/participar")
@requer_login
def participar_resenha():
    filtro = request.args.get("filtro", "recentes")
    if filtro not in ("look", "achados"):
        filtro = "recentes"
    if cartas.esta_suspenso(g.uid):
        flash("Tua conta está em revisão. A Resenha volta quando a conta for liberada.")
        return redirect(url_for("auth.perfil"))
    anos = idade(g.usuario["nascimento"])
    if anos is None:
        return redirect(url_for("auth.editar_perfil", completar=1, proximo=url_for("main.participar_resenha", filtro=filtro)))
    if anos < IDADE_MINIMA_SOCIAL:
        flash("A Resenha é para quem tem 18 anos ou mais.")
        return redirect(url_for("auth.perfil"))
    if tem_passe():
        return redirect(url_for("main.resenha", filtro=filtro))
    return redirect(url_for("passe.pagina", resenha=filtro))


@bp.post("/resenha/enquete/<enquete_id>/votar")
@requer_login
def votar(enquete_id):
    db = get_db()
    if enquete_id.startswith("inicio-"):
        db.execute("BEGIN IMMEDIATE")
        ativa = enquetes.ativa()
        if not ativa or enquetes.chave(ativa) != enquete_id:
            abort(404)
        if request.form.get("versao", type=int) != ativa["versao"]:
            db.rollback()
            flash("A enquete foi atualizada. Confere as opções e vota de novo.")
            return redirect(url_for("main.inicio") + "#enquete-inicio")
        opcoes = enquetes.opcoes(ativa)
    elif enquete_id in ENQUETES_POR_ID:
        opcoes = ENQUETES_POR_ID[enquete_id]["opcoes"]
    else:
        abort(404)
    opcao = request.form.get("opcao", type=int)
    if opcao is None or not 0 <= opcao < len(opcoes):
        abort(400)
    db.execute("""INSERT INTO votos (user_id, enquete_id, opcao) VALUES (?, ?, ?)
                  ON CONFLICT(user_id, enquete_id) DO UPDATE SET opcao = excluded.opcao""", (g.uid, enquete_id, opcao))
    db.commit()
    if enquete_id.startswith("inicio-"):
        return redirect(url_for("main.inicio") + "#enquete-inicio")
    return _voltar("main.inicio")


# ------------------------------------------------------------------ Bora, guia!
@bp.get("/guia")
def guia():
    if not data.GUIA_ATIVO:
        return redirect(url_for("main.mais"))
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
@bp.get("/sobre")
def status():
    return render_template("status.html")


TEXTOS_LEGAIS = {"atualizada_em": "14/12/2026", "contato": "appzeiros@gmail.com"}


@bp.get("/privacidade")
def privacidade():
    return render_template("privacidade.html", **TEXTOS_LEGAIS)


@bp.get("/termos")
def termos():
    return render_template("termos.html", **TEXTOS_LEGAIS)


@bp.route("/contato", methods=["GET", "POST"])
def contato():
    from .contas_email import validar_formulario

    erro = None
    if request.method == "POST":
        validar_formulario()
        assunto = request.form.get("assunto", "")
        mensagem = request.form.get("mensagem", "").strip()
        email = request.form.get("email", "").strip()
        if assunto not in data.ASSUNTOS_CONTATO or not 1 <= len(mensagem) <= 1500:
            erro = "Escolhe um assunto e escreve uma mensagem de até 1.500 caracteres."
        elif email and (len(email) > 120 or not EMAIL_RE.fullmatch(email)):
            erro = "Confere teu e-mail para retorno."
        else:
            db = get_db()
            db.execute("INSERT INTO contatos (assunto, mensagem, email) VALUES (?, ?, ?)",
                       (assunto, mensagem, email or None))
            db.commit()
            flash("Mensagem recebida! Valeu por falar com a gente.")
            return redirect(url_for("main.contato"))
    dados = request.form if request.method == "POST" else {
        "assunto": request.args.get("assunto", ""), "mensagem": request.args.get("mensagem", "")[:300]}
    return render_template("contato.html", assuntos=data.ASSUNTOS_CONTATO, dados=dados,
                           erro=erro), 400 if erro else 200


@bp.get("/saude")
def saude():
    return {"ok": True}
