"""Artes pro story: contador Meu São João e RG Junino (brincadeira).

As imagens são desenhadas no navegador (canvas). A foto escolhida do celular
nunca sai do aparelho. A foto do Google passa por /artes/foto-perfil para o
canvas poder usá-la (mesma origem), só de hosts do Google.
"""
from __future__ import annotations

import urllib.error
import urllib.request
from datetime import date
from urllib.parse import urlparse

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from . import core, data
from .auth import requer_login, esta_logado
from .db import get_db, usa_postgres
from .passe import tem_passe

bp = Blueprint("artes", __name__)

HOSTS_FOTO = (".googleusercontent.com",)
LIMITE_FOTO = 3 * 1024 * 1024
TIPOS_FOTO = {"image/jpeg", "image/png", "image/webp", "image/gif"}  # nunca SVG (pode ter script)


def _numero_rg() -> str:
    db = get_db()
    row = db.execute("SELECT numero FROM usuarios WHERE id = ?", (g.uid,)).fetchone()
    if not row:
        return "CG-2027-000000"
    n = row["numero"]
    if n is None:
        # número fixo por conta: no SQLite antigo era o rowid; depois, o próximo da fila
        if usa_postgres():
            n = db.execute("SELECT COALESCE(MAX(numero), 0) + 1 FROM usuarios").fetchone()[0]
        else:
            n = db.execute("SELECT rowid FROM usuarios WHERE id = ?", (g.uid,)).fetchone()[0]
        db.execute("UPDATE usuarios SET numero = ? WHERE id = ? AND numero IS NULL", (n, g.uid))
        db.commit()
    return f"CG-2027-{n:06d}"


def dados_arte() -> dict:
    u = g.usuario
    db = get_db()
    dias = db.execute("SELECT COUNT(*) FROM presencas WHERE user_id = ?", (g.uid,)).fetchone()[0]
    total = u["total_dias"]
    return {
        "nome": u["nome"], "apelido": u["apelido"] or "", "cidade": u["cidade"] or "",
        "tipo": u["tipo_forrozeiro"] or "", "danca": u["danca"] or "", "comida": u["comida"] or "",
        "artista": u["artista"] or "", "dias": dias, "total": total,
        "titulo": core.titulo(dias, total) or "", "passe": tem_passe(),
        "rg": _numero_rg(), "emissao": date.today().strftime("%d/%m/%Y"),
    }


@bp.get("/artes")
def pagina():
    tipo = request.args.get("tipo", "contador")
    if tipo not in ("contador", "rg"):
        tipo = "contador"
    foto = g.usuario["foto"] or ""
    tem_foto = bool(esta_logado() and (foto.startswith("/fotos/") or _foto_permitida(foto)))
    return render_template("artes.html", tipo=tipo, dados=dados_arte(), tem_foto_perfil=tem_foto,
                           tipos=data.TIPOS_FORROZEIRO, dancas=data.DANCAS)


@bp.post("/artes/rg")
@requer_login
def salvar_rg():
    f = request.form

    def campo(nome, limite, opcoes=None):
        v = (f.get(nome) or "").strip()[:limite]
        if opcoes is not None and v not in opcoes:
            return None
        return v or None

    db = get_db()
    db.execute(
        """UPDATE usuarios SET nome = COALESCE(?, nome), apelido = ?, cidade = COALESCE(?, cidade),
               tipo_forrozeiro = ?, danca = ?, comida = ?, artista = ? WHERE id = ?""",
        (campo("nome", 30), campo("apelido", 30), campo("cidade", 40),
         campo("tipo", 40, data.TIPOS_FORROZEIRO), campo("danca", 30, data.DANCAS),
         campo("comida", 40), campo("artista", 40), g.uid))
    db.commit()
    flash("RG Junino atualizado!")
    return redirect(url_for("artes.pagina", tipo="rg"))


def _foto_permitida(url: str) -> bool:
    try:
        p = urlparse(url)
    except ValueError:
        return False
    return p.scheme == "https" and bool(p.hostname) and p.hostname.endswith(HOSTS_FOTO)


class _SoRedirecionaProGoogle(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _foto_permitida(newurl):
            raise urllib.error.URLError("redirecionamento para fora do Google")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_abridor = urllib.request.build_opener(_SoRedirecionaProGoogle)


@bp.get("/artes/foto-perfil")
def foto_perfil():
    """Repassa a foto do Google pela mesma origem (o canvas não aceita imagem de outro site)."""
    if not esta_logado():
        abort(404)
    url = g.usuario["foto"]
    if url and url.startswith("/fotos/"):
        return redirect(url)  # já é da mesma origem
    if not url or not _foto_permitida(url):
        abort(404)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TuVaiProPP/1.0"})
        with _abridor.open(req, timeout=8) as r:
            tipo = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if tipo not in TIPOS_FOTO:
                abort(404)
            corpo = r.read(LIMITE_FOTO + 1)
    except (urllib.error.URLError, TimeoutError):
        abort(404)
    if len(corpo) > LIMITE_FOTO:
        abort(404)
    return Response(corpo, mimetype=tipo, headers={"Cache-Control": "private, max-age=3600",
                                                        "X-Content-Type-Options": "nosniff"})
