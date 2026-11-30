"""PP City: maquete 3D do Parque do Povo e arredores, com os pontos do PP por cima.

As formas (ruas, quadras, parques, açude, prédios) vêm do OpenStreetMap e ficam em
static/pp-city/cena.json (gerado uma vez por tools/gerar_cena_pp_city.py): ninguém desenha o parque à mão.
Os pontos do PP (palcos, banheiros, entradas...) são marcados pela moderação tocando na maquete.
"""
from __future__ import annotations

from flask import Blueprint, abort, g, jsonify, render_template, request

from .contas_email import csrf_conta
from .db import get_db

bp = Blueprint("city", __name__)

TIPOS = [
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
# Só aceita pontos dentro da área da maquete (centro da cena.json ± ~520 m)
LIMITES = {"lat": (-7.2280, -7.2180), "lon": (-35.8930, -35.8830)}


def _ponto(r) -> dict:
    t = TIPOS_POR_ID.get(r["tipo"], TIPOS_POR_ID["outro"])
    return {"id": r["id"], "nome": r["nome"], "tipo": t["id"], "emoji": t["emoji"], "tipo_nome": t["nome"],
            "descricao": r["descricao"] or "", "lat": r["lat"], "lon": r["lon"]}


def _pontos() -> list:
    return [_ponto(r) for r in get_db().execute("SELECT * FROM city_pontos ORDER BY id")]


def _admin() -> bool:
    from .moderacao import eh_moderador
    return eh_moderador()


@bp.get("/pp-city")
def mapa():
    return render_template("city.html", tipos=TIPOS, admin=_admin())


@bp.get("/pp-city/pontos.json")
def pontos():
    return jsonify(pontos=_pontos()), 200, {"Cache-Control": "no-store"}


def _checar_csrf():
    import hmac
    enviado = request.headers.get("X-CSRF") or request.form.get("csrf", "")
    if not hmac.compare_digest(csrf_conta().encode(), enviado.encode()):
        abort(400)


@bp.post("/pp-city/pontos")
def criar_ponto():
    if not _admin():
        abort(404)
    _checar_csrf()
    dados = request.get_json(silent=True) or {}
    nome = " ".join(str(dados.get("nome") or "").split())[:60]
    tipo = dados.get("tipo")
    descricao = " ".join(str(dados.get("descricao") or "").split())[:200] or None
    try:
        lat, lon = float(dados.get("lat")), float(dados.get("lon"))
    except (TypeError, ValueError):
        abort(400)
    if (not nome or tipo not in TIPOS_POR_ID
            or not LIMITES["lat"][0] <= lat <= LIMITES["lat"][1]
            or not LIMITES["lon"][0] <= lon <= LIMITES["lon"][1]):
        abort(400)
    db = get_db()
    pid = db.execute("INSERT INTO city_pontos (nome, tipo, descricao, lat, lon, criado_por) VALUES (?, ?, ?, ?, ?, ?)",
                     (nome, tipo, descricao, lat, lon, g.uid)).lastrowid
    db.commit()
    r = db.execute("SELECT * FROM city_pontos WHERE id = ?", (pid,)).fetchone()
    return jsonify(ponto=_ponto(r)), 201


@bp.post("/pp-city/pontos/<int:pid>/apagar")
def apagar_ponto(pid):
    if not _admin():
        abort(404)
    _checar_csrf()
    db = get_db()
    if not db.execute("DELETE FROM city_pontos WHERE id = ?", (pid,)).rowcount:
        abort(404)
    db.commit()
    return "", 204
