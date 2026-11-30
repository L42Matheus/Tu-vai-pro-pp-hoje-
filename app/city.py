"""PP City: maquete 3D do Parque do Povo e arredores, com os pontos do PP por cima.

As formas (ruas, quarteirões, parques, açude, prédios) vêm do OpenStreetMap e ficam em
static/pp-city/cena.json (gerado uma vez por tools/gerar_cena_pp_city.py): ninguém desenha o parque à mão.

Pontos:
- a moderação marca os oficiais (palcos, entradas...), que já nascem conferidos;
- qualquer pessoa logada marca o que achar (barraca, banheiro, comida, ponto de encontro...).
  Aparece na hora; a moderação confere depois e, com DENUNCIAS_PARA_ESCONDER denúncias de pessoas
  diferentes, o ponto sai do ar até a revisão. Assim o mapa fica vivo e com os lugares certos.
- No futuro, lojas do PP Market (perfil pago) terão o ponto ligado à loja, com selo de verificada.
"""
from __future__ import annotations

import hmac
from urllib.parse import quote

from flask import Blueprint, abort, g, jsonify, render_template, request

from .auth import esta_logado
from .contas_email import csrf_conta
from .db import get_db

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
MOTIVOS = {"lugar_errado": "Lugar errado", "nao_existe": "Não existe", "outro": "Outro problema"}
DENUNCIAS_PARA_ESCONDER = 3
MAX_MARCACOES_POR_PESSOA = 5
# Só aceita pontos dentro da área da maquete (centro da cena.json ± ~520 m)
LIMITES = {"lat": (-7.2280, -7.2180), "lon": (-35.8930, -35.8830)}


def _ponto(r) -> dict:
    t = TIPOS_POR_ID.get(r["tipo"], TIPOS_POR_ID["outro"])
    meu = esta_logado() and r["criado_por"] == g.uid
    texto = f"Oi! Vi {r['nome']} no mapa do PP City."
    return {"id": r["id"], "nome": r["nome"], "tipo": t["id"], "emoji": t["emoji"], "tipo_nome": t["nome"],
            "descricao": r["descricao"] or "", "lat": r["lat"], "lon": r["lon"],
            "da_galera": r["origem"] == "galera", "meu": meu,
            "whatsapp": f"https://wa.me/{r['whatsapp']}?text={quote(texto)}" if r["whatsapp"] else None}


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
    return render_template("city.html", tipos=TIPOS, admin=_admin(), logado=esta_logado(),
                           motivos=MOTIVOS, max_marcacoes=MAX_MARCACOES_POR_PESSOA)


@bp.get("/pp-city/pontos.json")
def pontos():
    rows = get_db().execute("SELECT * FROM city_pontos WHERE oculto = 0 ORDER BY id")
    return jsonify(pontos=[_ponto(r) for r in rows]), 200, {"Cache-Control": "no-store"}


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
    """Qualquer pessoa logada marca um ponto (barraca, banheiro, comida...); aparece na hora."""
    if not esta_logado():
        abort(401)
    _checar_csrf()
    dados = request.get_json(silent=True) or {}
    nome = _texto(dados, "nome", 50)
    tipo = dados.get("tipo") or "barraca"
    if tipo not in TIPOS_POR_ID:
        abort(400)
    if len(nome) < 2:
        return jsonify(erro="Dá um nome pro ponto."), 400
    from .market import whatsapp_limpo
    try:
        whatsapp = whatsapp_limpo(str(dados.get("whatsapp") or ""))
    except ValueError:
        return jsonify(erro="WhatsApp inválido. Usa DDD + número, ex.: (83) 99999-9999."), 400
    lat, lon = _local(dados)
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    minhas = db.execute("SELECT COUNT(*) FROM city_pontos WHERE criado_por = ? AND origem = 'galera'",
                        (g.uid,)).fetchone()[0]
    if minhas >= MAX_MARCACOES_POR_PESSOA:
        db.commit()
        return jsonify(erro=f"Cada pessoa marca até {MAX_MARCACOES_POR_PESSOA} pontos. Apaga um pra marcar outro."), 400
    pid = db.execute("""INSERT INTO city_pontos (nome, tipo, descricao, lat, lon, criado_por, origem, whatsapp)
                        VALUES (?, ?, ?, ?, ?, ?, 'galera', ?)""",
                     (nome, tipo, _texto(dados, "descricao", 140) or None, lat, lon, g.uid, whatsapp)).lastrowid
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
