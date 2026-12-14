"""Verificação do Meu par: selfie com um gesto sorteado, conferida pela moderação.

Pra aparecer no Meu par, a pessoa precisa:
1. ter foto no perfil;
2. mandar uma selfie fazendo o gesto que o app sorteou (prova que é uma pessoa de verdade, agora);
3. ter a selfie aprovada pela moderação (o rosto bate com a foto do perfil).

A selfie só serve pra essa conferência: depois da decisão ela é apagada do banco.
Trocar a foto do perfil desfaz a verificação (senão dava pra verificar e trocar de rosto).
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from io import BytesIO

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from PIL import Image, ImageOps

from .auth import requer_social
from .contas_email import validar_formulario
from .db import get_db

bp = Blueprint("verificacao", __name__)

GESTOS = {
    "joinha": ("👍", "Faz um joinha do lado do rosto"),
    "paz": ("✌️", "Faz o sinal de paz e amor (dois dedos)"),
    "queixo": ("🤔", "Coloca a mão no queixo"),
    "orelha": ("👂", "Segura a orelha com uma mão"),
    "tres": ("🖐️", "Mostra três dedos levantados"),
}
MOTIVOS_RECUSA = {
    "gesto": "O gesto da selfie não é o que o app pediu.",
    "rosto": "O rosto da selfie não bate com a foto do teu perfil.",
    "foto": "A selfie ficou escura, cortada ou sem mostrar o rosto direito.",
}
LIMITE_ARQUIVO = 10 * 1024 * 1024
ENVIOS_POR_DIA = 5


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def situacao(uid: str) -> dict:
    """{'status': 'verificado' | 'pendente' | 'recusada' | 'nenhuma', 'motivo': ...}"""
    db = get_db()
    u = db.execute("SELECT verificado_em FROM usuarios WHERE id = ?", (uid,)).fetchone()
    if u and u["verificado_em"]:
        return {"status": "verificado", "motivo": None}
    v = db.execute("SELECT status, motivo FROM verificacoes WHERE user_id = ? AND status IN ('pendente', 'recusada')"
                   " ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    if not v:
        return {"status": "nenhuma", "motivo": None}
    return {"status": v["status"], "motivo": v["motivo"]}


def verificado(uid: str) -> bool:
    return situacao(uid)["status"] == "verificado"


def desfazer(uid: str) -> bool:
    """Foto do perfil mudou: a verificação (e o que estava esperando análise) deixa de valer."""
    db = get_db()
    tinha = db.execute("SELECT verificado_em FROM usuarios WHERE id = ?", (uid,)).fetchone()
    db.execute("UPDATE usuarios SET verificado_em = NULL WHERE id = ?", (uid,))
    db.execute("UPDATE verificacoes SET status = 'cancelada', selfie = NULL, revisado_em = ? "
               "WHERE user_id = ? AND status = 'pendente'", (_agora(), uid))
    return bool(tinha and tinha["verificado_em"])


def _gesto_da_vez() -> str:
    gesto = session.get("gesto_verificacao")
    if gesto not in GESTOS:
        gesto = secrets.choice(list(GESTOS))
        session["gesto_verificacao"] = gesto
    return gesto


def _preparar_selfie(arquivo) -> bytes | None:
    if not arquivo:
        return None
    dados = arquivo.read(LIMITE_ARQUIVO + 1)
    if not dados or len(dados) > LIMITE_ARQUIVO:
        return None
    try:
        with Image.open(BytesIO(dados)) as imagem:
            if imagem.format not in ("JPEG", "PNG", "WEBP", "HEIF", "MPO") or imagem.width * imagem.height > 50_000_000:
                return None
            imagem = ImageOps.exif_transpose(imagem).convert("RGB")
            imagem.thumbnail((1080, 1440))
            saida = BytesIO()
            imagem.save(saida, format="JPEG", quality=82)
            return saida.getvalue()
    except Exception:  # arquivo que não é imagem de verdade
        return None


@bp.get("/meu-par/verificar")
@requer_social
def pagina():
    return render_template("verificar.html", situacao=situacao(g.uid), tem_foto=bool(g.usuario["foto"]),
                           gesto=GESTOS[_gesto_da_vez()])


@bp.post("/meu-par/verificar")
@requer_social
def enviar():
    validar_formulario()
    if not g.usuario["foto"]:
        flash("Primeiro coloca uma foto tua no perfil: é com ela que a gente compara a selfie.")
        return redirect(url_for("verificacao.pagina"))
    if situacao(g.uid)["status"] == "verificado":
        return redirect(url_for("main.meu_par"))
    if request.form.get("aceite") != "sim":
        flash("Pra mandar a selfie, aceita o uso dela só pra verificação.")
        return redirect(url_for("verificacao.pagina"))
    db = get_db()
    ontem = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    envios = db.execute("SELECT COUNT(*) FROM verificacoes WHERE user_id = ? AND criado_em > ?",
                        (g.uid, ontem)).fetchone()[0]
    if envios >= ENVIOS_POR_DIA:
        flash("Tu já mandou muitas selfies hoje. Tenta de novo amanhã.")
        return redirect(url_for("verificacao.pagina"))
    selfie = _preparar_selfie(request.files.get("selfie"))
    if selfie is None:
        flash("Não deu pra ler a selfie. Tira de novo com a câmera do celular (JPG ou PNG, até 10 MB).")
        return redirect(url_for("verificacao.pagina"))
    gesto = _gesto_da_vez()
    db.execute("UPDATE verificacoes SET status = 'substituida', selfie = NULL WHERE user_id = ? AND status = 'pendente'",
               (g.uid,))
    db.execute("INSERT INTO verificacoes (user_id, gesto, selfie) VALUES (?, ?, ?)", (g.uid, gesto, selfie))
    db.commit()
    session.pop("gesto_verificacao", None)
    flash("Selfie enviada! A equipe confere e te libera no Meu par, normalmente em poucas horas.")
    return redirect(url_for("main.meu_par"))


# ------------------------------------------------------------------ moderação
def pendentes() -> list:
    rows = get_db().execute(
        """SELECT v.id, v.user_id, v.gesto, v.criado_em, u.nome, u.foto, u.nascimento FROM verificacoes v
           JOIN usuarios u ON u.id = v.user_id WHERE v.status = 'pendente' ORDER BY v.id""").fetchall()
    return [{**dict(r), "gesto_info": GESTOS.get(r["gesto"], ("❓", r["gesto"]))} for r in rows]


def selfie(vid: int) -> bytes:
    row = get_db().execute("SELECT selfie FROM verificacoes WHERE id = ? AND status = 'pendente'", (vid,)).fetchone()
    if not row or not row["selfie"]:
        abort(404)
    return bytes(row["selfie"])


def decidir(vid: int, aprovar: bool, motivo: str | None, moderador: str) -> str | None:
    """Aprova ou recusa; apaga a selfie. Devolve o user_id (ou None se não havia nada pendente)."""
    db = get_db()
    v = db.execute("SELECT user_id FROM verificacoes WHERE id = ? AND status = 'pendente'", (vid,)).fetchone()
    if not v:
        return None
    agora = _agora()
    db.execute("UPDATE verificacoes SET status = ?, motivo = ?, selfie = NULL, revisado_em = ?, revisado_por = ? "
               "WHERE id = ?", ("aprovada" if aprovar else "recusada", None if aprovar else motivo, agora, moderador, vid))
    if aprovar:
        db.execute("UPDATE usuarios SET verificado_em = ? WHERE id = ?", (agora, v["user_id"]))
    return v["user_id"]
