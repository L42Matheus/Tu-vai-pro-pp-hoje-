"""PP City: maquete 3D do Parque do Povo e arredores, com os pontos do PP por cima.

As formas (ruas, quarteirões, parques, açude, prédios) vêm do OpenStreetMap e ficam em
dados_pp_city/cena.json (gerado por tools/gerar_cena_pp_city.py).

Pontos:
- a moderação marca os oficiais (palcos, entradas...), que já nascem conferidos;
- pessoas logadas marcam pontos de referência (banheiros, entradas e pontos de encontro).
  Aparece na hora; a moderação confere depois e, com DENUNCIAS_PARA_ESCONDER denúncias de pessoas
  diferentes, o ponto sai do ar até a revisão. Assim o mapa fica vivo e com os lugares certos.
- Barracas da Área da loja (perfil pago e aprovado) marcam o próprio lugar e viram pino com selo de verificada.
"""
from __future__ import annotations

import hashlib
import hmac
from math import ceil
from pathlib import Path
from time import time

from flask import (Blueprint, abort, current_app, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from itsdangerous import BadSignature, URLSafeSerializer

from .auth import esta_logado
from .contas_email import csrf_conta
from .db import TURMA_DA_COMUNIDADE_SQL, get_db

bp = Blueprint("city", __name__)

TIPOS = [
    ("barraca", "🛖", "Barraca"),
    ("palco", "🎤", "Palco"),
    ("marco", "📍", "Ponto conhecido"),
    ("entrada", "🚪", "Entrada"),
    ("banheiro", "🚻", "Banheiro"),
    ("saude", "⛑️", "Saúde e segurança"),
    ("comida", "🌽", "Comida"),
    ("encontro", "👋", "Ponto de encontro"),
    ("transporte", "🚌", "Ônibus e táxi"),
    ("outro", "⭐", "Outro"),
]
TIPOS_POR_ID = {t[0]: {"id": t[0], "emoji": t[1], "nome": t[2]} for t in TIPOS}
TIPOS_GALERA = [tipo for tipo in TIPOS if tipo[0] != "barraca"]
MOTIVOS = {"lugar_errado": "Lugar errado", "nao_existe": "Não existe", "outro": "Outro problema"}
DENUNCIAS_PARA_ESCONDER = 3
MAX_MARCACOES_POR_PESSOA = 5
PREVIA_SEGUNDOS = 60
COOKIE_VISITA = "pp_city_visita"
# Contra aba anônima / limpar cookies: cada IP ganha só PREVIAS_POR_IP prévia(s) por dia.
PREVIAS_POR_IP = 1
JANELA_PREVIAS = 24 * 3600
# Só aceita pontos dentro da área da maquete (centro da cena.json ± ~520 m)
LIMITES = {"lat": (-7.2280, -7.2180), "lon": (-35.8930, -35.8830)}


def _ip_embaralhado() -> str:
    """Guarda só um hash do IP (com a chave do app), nunca o número em si."""
    ip = request.remote_addr or "-"
    return hashlib.sha256(f"{current_app.secret_key}:{ip}".encode()).hexdigest()[:32]


def _nova_previa(agora: float) -> float:
    """Prazo de uma prévia nova; se o IP já gastou as prévias do dia, o prazo já nasce vencido."""
    db = get_db()
    ip = _ip_embaralhado()
    db.execute("DELETE FROM city_previas WHERE criado_em < ?", (agora - JANELA_PREVIAS,))
    usadas = db.execute("SELECT COUNT(*) FROM city_previas WHERE ip = ? AND criado_em >= ?",
                        (ip, agora - JANELA_PREVIAS)).fetchone()[0]
    if usadas >= current_app.config.get("PP_CITY_PREVIAS_POR_IP", PREVIAS_POR_IP):
        return agora
    db.execute("INSERT INTO city_previas (ip, criado_em) VALUES (?, ?)", (ip, agora))
    db.commit()
    return agora + PREVIA_SEGUNDOS


def _assinatura_visita():
    return URLSafeSerializer(current_app.secret_key, salt=COOKIE_VISITA)


def _prazo_do_navegador():
    cookie = request.cookies.get(COOKIE_VISITA)
    if cookie:
        try:
            return _assinatura_visita().loads(cookie)
        except BadSignature:
            return None


@bp.after_request
def guardar_prazo_do_navegador(resposta):
    prazo = g.get("city_prazo_cookie")
    if prazo is not None:
        resposta.set_cookie(
            COOKIE_VISITA, _assinatura_visita().dumps(prazo),
            max_age=current_app.permanent_session_lifetime, path=url_for("city.mapa"),
            secure=current_app.config["SESSION_COOKIE_SECURE"], httponly=True, samesite="Lax",
        )
    return resposta


@bp.before_request
def limitar_visita_ao_mapa():
    if request.endpoint not in {"city.mapa", "city.cena", "city.pontos", "city.agora_json"}:
        return
    from .lojista import lojista_atual

    from .passe import tem_passe
    g.city_logado = esta_logado()
    g.city_tempo_restante = None
    # mapa liberado: quem tem o Passe, as lojas (marcam a barraca) e a moderação
    if (g.city_logado and tem_passe(g.uid)) or lojista_atual() is not None or _admin():
        return

    agora = time()
    prazo_navegador = _prazo_do_navegador()
    prazo = g.usuario["pp_city_prazo_visita"]
    if prazo is None or (prazo_navegador is not None and prazo_navegador < prazo):
        if prazo_navegador is not None:
            prazo_inicial = prazo_navegador
        elif "pp_city_prazo_visita" in session:
            prazo_inicial = session["pp_city_prazo_visita"]
        else:
            prazo_inicial = _nova_previa(agora)  # visitante novo (ou aba anônima): conta pro IP
        prazo = prazo_inicial
        if g.city_logado:  # conta sem Passe: o prazo fica na conta (vale em qualquer aparelho)
            db = get_db()
            prazo = db.execute(
                """UPDATE usuarios SET pp_city_prazo_visita = CASE
                     WHEN pp_city_prazo_visita IS NULL OR pp_city_prazo_visita > ? THEN ?
                     ELSE pp_city_prazo_visita END
                   WHERE id = ? RETURNING pp_city_prazo_visita""",
                (prazo_inicial, prazo_inicial, g.uid),
            ).fetchone()[0]
            db.commit()
        session["pp_city_prazo_visita"] = prazo  # visitante: fica na sessão, no cookie e no IP
    if prazo_navegador != prazo:
        g.city_prazo_cookie = prazo
    if prazo > agora:
        g.city_tempo_restante = ceil(prazo - agora)
        return

    oferta = url_for("passe.pagina", origem="pp-city")
    if request.endpoint == "city.mapa":
        return redirect(oferta)
    return jsonify(erro="A visita ao PP City terminou.", proximo=oferta), 403, {"Cache-Control": "no-store"}


def _ponto(r) -> dict:
    t = TIPOS_POR_ID.get(r["tipo"], TIPOS_POR_ID["outro"])
    meu = esta_logado() and r["criado_por"] == g.uid
    return {"id": r["id"], "nome": r["nome"], "tipo": t["id"], "emoji": t["emoji"], "tipo_nome": t["nome"],
            "descricao": r["descricao"] or "", "lat": r["lat"], "lon": r["lon"],
            "da_galera": r["origem"] == "galera", "meu": meu}


def _admin() -> bool:
    from .moderacao import eh_moderador
    return eh_moderador()


def _checar_csrf():
    enviado = request.headers.get("X-CSRF") or request.form.get("csrf", "")
    if not hmac.compare_digest(csrf_conta().encode(), enviado.encode()):
        abort(400)


def _local(dados):
    try:
        lat, lon = float(dados.get("lat")), float(dados.get("lon"))
    except (TypeError, ValueError):
        abort(400)
    if not (LIMITES["lat"][0] <= lat <= LIMITES["lat"][1] and LIMITES["lon"][0] <= lon <= LIMITES["lon"][1]):
        abort(400)
    return lat, lon


def _texto(dados, campo, limite):
    return " ".join(str(dados.get(campo) or "").split())[:limite]


@bp.get("/pp-city")
def mapa():
    from .lojista import barraca_para_marcar
    from .market import ponto_exemplo

    admin = _admin()
    return render_template("city.html", tipos=TIPOS if admin else TIPOS_GALERA, admin=admin, logado=g.city_logado,
                           motivos=MOTIVOS, max_marcacoes=MAX_MARCACOES_POR_PESSOA,
                           tempo_restante=g.city_tempo_restante,
                           loja_marcar=barraca_para_marcar(request.args.get("barraca", type=int)),
                           ponto_exemplo=ponto_exemplo(request.args.get("ver")))


@bp.get("/pp-city/cena.json")
def cena():
    resposta = send_file(Path(__file__).with_name("dados_pp_city") / "cena.json")
    resposta.headers["Cache-Control"] = "private, no-cache"
    return resposta


@bp.get("/pp-city/pontos.json")
def pontos():
    from .lojista import pontos_no_mapa
    rows = get_db().execute("SELECT * FROM city_pontos WHERE oculto = 0 ORDER BY id")
    return jsonify(pontos=[_ponto(r) for r in rows] + pontos_no_mapa()), 200, {"Cache-Control": "no-store"}


@bp.post("/pp-city/pontos")
def criar_ponto():
    """Moderação marca pontos fixos de qualquer tipo."""
    if not _admin():
        abort(404)
    _checar_csrf()
    dados = request.get_json(silent=True) or {}
    nome, tipo = _texto(dados, "nome", 60), dados.get("tipo")
    if not nome or tipo not in TIPOS_POR_ID:
        abort(400)
    lat, lon = _local(dados)
    db = get_db()
    pid = db.execute("""INSERT INTO city_pontos (nome, tipo, descricao, lat, lon, criado_por, origem, revisado)
                        VALUES (?, ?, ?, ?, ?, ?, 'moderacao', 1)""",
                     (nome, tipo, _texto(dados, "descricao", 200) or None, lat, lon, g.uid)).lastrowid
    db.commit()
    return jsonify(ponto=_ponto(db.execute("SELECT * FROM city_pontos WHERE id = ?", (pid,)).fetchone())), 201


@bp.post("/pp-city/marcacoes")
def criar_marcacao():
    """Adiciona um ponto de referência marcado pela galera."""
    if not esta_logado():
        abort(401)
    _checar_csrf()
    dados = request.get_json(silent=True) or {}
    nome = _texto(dados, "nome", 50)
    tipo = dados.get("tipo")
    if tipo == "barraca":
        return jsonify(erro="Pra cadastrar tua barraca, vai pra Área da loja."), 403
    if tipo not in TIPOS_POR_ID:
        abort(400)
    if len(nome) < 2:
        return jsonify(erro="Dá um nome pro ponto."), 400
    if dados.get("whatsapp"):
        return jsonify(erro="O WhatsApp comercial é cadastrado na Área da loja."), 400
    lat, lon = _local(dados)
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    minhas = db.execute("SELECT COUNT(*) FROM city_pontos WHERE criado_por = ? AND origem = 'galera'",
                        (g.uid,)).fetchone()[0]
    if minhas >= MAX_MARCACOES_POR_PESSOA:
        db.commit()
        return jsonify(erro=f"Cada pessoa marca até {MAX_MARCACOES_POR_PESSOA} pontos. Apaga um pra marcar outro."), 400
    pid = db.execute("""INSERT INTO city_pontos (nome, tipo, descricao, lat, lon, criado_por, origem)
                        VALUES (?, ?, ?, ?, ?, ?, 'galera')""",
                     (nome, tipo, _texto(dados, "descricao", 140) or None, lat, lon, g.uid)).lastrowid
    db.commit()
    return jsonify(ponto=_ponto(db.execute("SELECT * FROM city_pontos WHERE id = ?", (pid,)).fetchone())), 201


@bp.post("/pp-city/pontos/<int:pid>/apagar")
def apagar_ponto(pid):
    if not esta_logado():
        abort(404)
    _checar_csrf()
    db = get_db()
    r = db.execute("SELECT criado_por, origem FROM city_pontos WHERE id = ?", (pid,)).fetchone()
    if r is None:
        abort(404)
    if not (_admin() or (r["origem"] == "galera" and r["criado_por"] == g.uid)):
        abort(403)
    db.execute("DELETE FROM city_pontos WHERE id = ?", (pid,))
    db.commit()
    return "", 204


@bp.post("/pp-city/pontos/<int:pid>/denunciar")
def denunciar(pid):
    if not esta_logado():
        abort(401)
    _checar_csrf()
    motivo = (request.get_json(silent=True) or {}).get("motivo")
    if motivo not in MOTIVOS:
        abort(400)
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    r = db.execute("SELECT criado_por, origem FROM city_pontos WHERE id = ? AND oculto = 0", (pid,)).fetchone()
    if r is None or r["origem"] != "galera":
        abort(404)
    if r["criado_por"] == g.uid:
        abort(403)
    db.execute("INSERT OR IGNORE INTO city_denuncias (ponto_id, user_id, motivo) VALUES (?, ?, ?)", (pid, g.uid, motivo))
    total = db.execute("SELECT COUNT(*) FROM city_denuncias WHERE ponto_id = ?", (pid,)).fetchone()[0]
    escondida = total >= DENUNCIAS_PARA_ESCONDER
    if escondida:
        db.execute("UPDATE city_pontos SET oculto = 1 WHERE id = ?", (pid,))
    db.commit()
    return jsonify(ok=True, escondida=escondida)


def para_moderacao() -> dict:
    """Marcações novas da galera pra conferir e as que saíram do ar por denúncia."""
    db = get_db()
    sql = """SELECT p.*, u.nome AS autor_nome,
                    (SELECT COUNT(*) FROM city_denuncias d WHERE d.ponto_id = p.id) AS denuncias
             FROM city_pontos p LEFT JOIN usuarios u ON u.id = p.criado_por WHERE p.origem = 'galera' AND {} ORDER BY p.id"""
    motivos = {}
    for d in db.execute("SELECT ponto_id, motivo FROM city_denuncias"):
        motivos.setdefault(d["ponto_id"], []).append(MOTIVOS.get(d["motivo"], d["motivo"]))
    def lista(onde):
        return [{**dict(r), "motivos": motivos.get(r["id"], [])} for r in db.execute(sql.format(onde))]
    return {"novas": lista("p.oculto = 0 AND p.revisado = 0"), "ocultas": lista("p.oculto = 1")}


# ------------------------------------------------------------------ camada "ao vivo" da maquete
from datetime import datetime, timedelta, timezone  # noqa: E402

from . import data, enquetes  # noqa: E402

FUSO_CG = timezone(timedelta(hours=-3))
DIAS_DA_SEMANA = {4: "Sexta", 5: "Sábado", 6: "Domingo", 0: "Segunda", 1: "Terça", 2: "Quarta", 3: "Quinta"}
VIRADA_DA_NOITE = 6  # até 6h da manhã ainda conta como a noite anterior


def _inicio(base: datetime, hora: str) -> datetime:
    h = int(hora.rstrip("h").split("h")[0])
    dia = base + timedelta(days=1) if h < 12 else base  # "00h" é a madrugada seguinte
    return dia.replace(hour=h, minute=0, second=0, microsecond=0)


def noite(agora: datetime) -> dict:
    """Programação da noite atual (ou da próxima com show), com o que passou, o que tá rolando e o próximo."""
    noite_de = (agora - timedelta(hours=VIRADA_DA_NOITE)).replace(hour=12, minute=0, second=0, microsecond=0)
    por_dia = {d["dia"]: d["atracoes"] for d in data.PROGRAMACAO}
    for extra in range(8):
        base = noite_de + timedelta(days=extra)
        dia = DIAS_DA_SEMANA[base.weekday()]
        if dia in por_dia:
            break
    else:
        return {"dia": None, "hoje": False, "shows": [], "agora": None, "proximo": None}
    atracoes = sorted(por_dia[dia], key=lambda a: _inicio(base, a[0]))
    inicios = [_inicio(base, a[0]) for a in atracoes]
    shows, atual, proximo = [], None, None
    for i, (hora, nome, local) in enumerate(atracoes):
        comeca = inicios[i]
        termina = inicios[i + 1] if i + 1 < len(inicios) else comeca + timedelta(hours=3)
        estado = "passou" if agora >= termina else "agora" if agora >= comeca else "depois"
        show = {"hora": hora, "nome": nome, "local": local, "estado": estado}
        if estado == "agora":
            atual = show
        elif estado == "depois" and proximo is None:
            proximo = {**show, "falta_min": int((comeca - agora).total_seconds() // 60)}
            show["estado"] = "proximo"
        shows.append(show)
    return {"dia": dia, "hoje": extra == 0, "shows": shows, "agora": atual, "proximo": proximo}


@bp.get("/pp-city/agora.json")
def agora_json():
    """Números da maquete, atualizados enquanto a pessoa está com o mapa aberto."""
    db = get_db()
    resposta = noite(datetime.now(FUSO_CG))
    evento = enquetes.ativa()
    resposta["evento"] = None
    if evento is not None:
        resposta["evento"] = {"atracao": evento["atracao"], "detalhes": evento["detalhes"],
                              "vao": len(enquetes.participantes(evento)) if evento["tipo"] == "presenca" else None}
    contagem = {r["tipo"]: r["n"] for r in db.execute(
        "SELECT tipo, COUNT(*) AS n FROM city_pontos WHERE oculto = 0 GROUP BY tipo")}
    resposta["barracas"] = contagem.get("barraca", 0)
    resposta["pontos"] = sum(contagem.values())
    resposta["turmas"] = []
    if g.city_logado:
        resposta["turmas"] = [dict(r) for r in db.execute(
            f"""SELECT gr.id, gr.nome, gr.quando, gr.onde,
                      (SELECT COUNT(*) FROM grupo_membros x WHERE x.grupo_id = gr.id AND x.confirmou = 1) AS confirmados,
                      (SELECT COUNT(*) FROM grupo_membros x WHERE x.grupo_id = gr.id) AS membros
               FROM grupos gr JOIN grupo_membros m ON m.grupo_id = gr.id
               WHERE m.user_id = ? AND {TURMA_DA_COMUNIDADE_SQL}
               ORDER BY gr.id DESC LIMIT 3""", (g.uid,))]
    return jsonify(resposta), 200, {"Cache-Control": "no-store"}
