"""PP Market: vitrine de quem vende no PP (comida, roupa, artesanato...).

O próprio vendedor cadastra a loja; ela só aparece depois que a moderação aprova.
A compra é combinada direto com o vendedor (WhatsApp/Instagram): o app não intermedeia.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import quote

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from .auth import IDADE_MINIMA_SOCIAL, esta_logado, idade, requer_login
from .contas_email import validar_formulario
from .db import get_db
from .feed import preparar_foto

bp = Blueprint("market", __name__)

CATEGORIAS = [
    ("comida", "🌽", "Comida"),
    ("bebida", "🥤", "Bebida"),
    ("look", "👒", "Roupa e look"),
    ("acessorios", "💍", "Acessórios"),
    ("artesanato", "🧺", "Artesanato"),
    ("servicos", "🛠️", "Serviços"),
    ("outros", "🛍️", "Outros"),
]
CATEGORIAS_POR_ID = {c[0]: {"id": c[0], "emoji": c[1], "nome": c[2]} for c in CATEGORIAS}
LIMITES = {"nome": 40, "descricao": 280, "preco_desde": 30, "onde": 80}
STATUS = {"pendente": "Em análise", "aprovada": "No ar", "recusada": "Não aprovada"}
# Lojas fixas da vitrine (cadastradas por nós, não pelo formulário).
EXEMPLOS = [
    {"slug": "afeto", "nome": "Aféto Confeitaria", "categoria": "comida",
     "descricao": "Doceria em Campina Grande desde 2012. De casa, com muito afeto pra ti.",
     "onde": "Campina Grande - PB", "logo": "parceiros/afeto.jpg", "whatsapp": "5583994092092",
     "instagram": "afetocg"},
]


# As lojas ilustrativas aparecem na vitrine de visitantes enquanto há poucas lojas reais.
MIN_LOJAS_REAIS = 4
LOJAS_EXEMPLO = [
    {"slug": "sao-joao-drinks", "nome": "São João Drinks", "categoria": "bebida",
     "descricao": "Quentão, batidas e bebidas geladas pra curtir o São João.",
     "itens": [
         ("Quentão", "R$ 8,00", "Quentinho, com gengibre e canela.", "quentao"),
         ("Batida de maracujá", "R$ 12,00", "Cremosa e servida com gelo.", "maracuja"),
         ("Água de coco", "R$ 6,00", "Gelada, servida no coco.", "coco"),
         ("Caipirinha de limão", "R$ 16,00", "Limão fresco e gelo.", "caipirinha"),
     ]},
    {"slug": "sabores-do-milho", "nome": "Sabores do Milho", "categoria": "comida",
     "descricao": "Pamonha, canjica e bolo de milho pra curtir o arraiá.",
     "mapa": (-7.2219238, -35.8895756),  # Parque Evaldo Cruz, a oeste do lago
     "itens": [
         ("Pamonha doce", "R$ 8,00", "De milho verde, servida na palha.", "pamonha"),
         ("Canjica", "R$ 7,00", "Cremosa, com canela por cima.", "canjica"),
         ("Bolo de milho", "R$ 9,00", "Uma fatia de bolo fofinho e dourado.", "bolo-de-milho"),
         ("Milho cozido", "R$ 6,00", "Espiga de milho verde servida com manteiga.", "milho-cozido"),
     ]},
    {"slug": "look-do-pp", "nome": "Look do PP", "categoria": "look",
     "descricao": "Roupas e acessórios com a cara do São João.",
     "itens": [
         ("Chapéu de palha", "R$ 30,00", "Palha trançada com faixa marrom.", "chapeu"),
         ("Camisa xadrez", "R$ 70,00", "Manga longa em xadrez vermelho e azul.", "camisa"),
         ("Lenço de chita", "R$ 20,00", "Estampa floral pra completar o look.", "lenco"),
     ]},
]
ACAO_POR_CATEGORIA = {"comida": "Ver cardápio", "bebida": "Ver cardápio", "look": "Ver coleção",
                      "acessorios": "Ver coleção"}


def acao_da_categoria(categoria: str) -> str:
    return ACAO_POR_CATEGORIA.get(categoria, "Ver produtos")


def _exemplo(e) -> dict:
    pasta = f"market-exemplos/{e['slug']}"
    itens = [{"nome": nome, "preco": preco, "descricao": descricao, "foto": f"{pasta}/{foto}.webp"}
             for nome, preco, descricao, foto in e["itens"]]
    return {**e, "itens": itens, "logo": f"{pasta}/logo.webp", "exemplo": True,
            "categoria_info": CATEGORIAS_POR_ID[e["categoria"]],
            "url": url_for("market.loja_exemplo", slug=e["slug"])}


def ponto_exemplo(pid: str | None) -> dict | None:
    if not pid or not pid.startswith("exemplo-") or esta_logado():
        return None
    loja = next((e for e in LOJAS_EXEMPLO if e["slug"] == pid.removeprefix("exemplo-") and e.get("mapa")), None)
    if loja is None:
        return None
    lat, lon = loja["mapa"]
    catalogo = _exemplo(loja)
    categoria = catalogo["categoria_info"]
    return {"id": pid, "nome": loja["nome"], "tipo": "barraca", "emoji": categoria["emoji"],
            "tipo_nome": categoria["nome"], "itens": [i["nome"] for i in catalogo["itens"][:3]],
            "logo": url_for("static", filename=catalogo["logo"]), "url": catalogo["url"],
            "lat": lat, "lon": lon, "exemplo": True, "fixo": True}


def _fixa(e) -> dict:
    texto = f"Oi! Vi a {e['nome']} no PP Market e queria saber mais."
    return {**e, "status": "aprovada", "status_nome": STATUS["aprovada"], "preco_desde": None, "tem_foto": False,
            "categoria_info": CATEGORIAS_POR_ID[e["categoria"]],
            "link_whatsapp": f"https://wa.me/{e['whatsapp']}?text={quote(texto)}",
            "link_instagram": f"https://instagram.com/{e['instagram']}"}


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def whatsapp_limpo(valor: str) -> str | None:
    """Só dígitos, com DDI 55. Aceita (83) 99999-9999, +55 83 ..., etc."""
    digitos = re.sub(r"\D", "", valor or "")
    if not digitos:
        return None
    if len(digitos) in (10, 11):
        digitos = "55" + digitos
    if not (12 <= len(digitos) <= 13 and digitos.startswith("55")):
        raise ValueError
    return digitos


def instagram_limpo(valor: str) -> str | None:
    valor = (valor or "").strip()
    valor = re.sub(r"^(https?://)?(www\.)?instagram\.com/", "", valor, flags=re.I).strip("/@ ")
    if not valor:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", valor):
        raise ValueError
    return valor


def _montar(r) -> dict:
    loja = {k: r[k] for k in r.keys() if k != "foto"}
    loja["categoria_info"] = CATEGORIAS_POR_ID.get(r["categoria"], CATEGORIAS_POR_ID["outros"])
    loja["tem_foto"] = bool(r["tem_foto"]) if "tem_foto" in r.keys() else r["foto"] is not None
    loja["status_nome"] = STATUS[r["status"]]
    texto = f"Oi! Vi a {r['nome']} no PP Market e queria saber mais."
    loja["link_whatsapp"] = f"https://wa.me/{r['whatsapp']}?text={quote(texto)}" if r["whatsapp"] else None
    loja["link_instagram"] = f"https://instagram.com/{r['instagram']}" if r["instagram"] else None
    return loja


COLUNAS = """id, dono, nome, categoria, descricao, preco_desde, onde, whatsapp, instagram, status, motivo,
             criado_em, atualizado_em, CASE WHEN foto IS NULL THEN 0 ELSE 1 END AS tem_foto"""


def _minha_loja():
    if not esta_logado():
        return None
    r = get_db().execute(f"SELECT {COLUNAS} FROM lojas WHERE dono = ?", (g.uid,)).fetchone()
    return _montar(r) if r else None


def _pode_ver(r) -> bool:
    from .moderacao import eh_moderador
    return r["status"] == "aprovada" or (esta_logado() and r["dono"] == g.uid) or eh_moderador()


@bp.get("/market")
def vitrine():
    categoria = request.args.get("categoria")
    if categoria not in CATEGORIAS_POR_ID:
        categoria = None
    filtros, params = ["status = 'aprovada'"], []
    if categoria:
        filtros.append("categoria = ?")
        params.append(categoria)
    lojas = [_montar(r) for r in get_db().execute(
        f"SELECT {COLUNAS} FROM lojas WHERE {' AND '.join(filtros)} ORDER BY decidido_em DESC, id DESC",
        params)]
    exemplos = [_fixa(e) for e in EXEMPLOS if not categoria or e["categoria"] == categoria]
    from .lojista import no_ar
    barracas = no_ar(categoria)
    de_exemplo = []
    if not esta_logado() and len(lojas) + len(no_ar()) < MIN_LOJAS_REAIS:
        no_mesmo_segmento = {(l["categoria"], l["nome"].casefold()) for l in (*lojas, *barracas, *exemplos)}
        de_exemplo = [
            _exemplo(e) for e in LOJAS_EXEMPLO
            if (not categoria or e["categoria"] == categoria)
            and (e["categoria"], e["nome"].casefold()) not in no_mesmo_segmento
        ]
    return render_template("market/vitrine.html", lojas=lojas, categorias=CATEGORIAS, categoria=categoria,
                           minha=_minha_loja(), exemplos=exemplos, barracas=barracas, de_exemplo=de_exemplo,
                           acao=acao_da_categoria)


@bp.get("/market/exemplo/<slug>")
def loja_exemplo(slug):
    e = next((e for e in LOJAS_EXEMPLO if e["slug"] == slug), None)
    if e is None:
        abort(404)
    if esta_logado():
        return redirect(url_for("market.vitrine", categoria=e["categoria"]))
    return render_template("market/exemplo.html", loja=_exemplo(e))


@bp.get("/market/loja/<int:lid>")
def loja(lid):
    r = get_db().execute(f"SELECT {COLUNAS} FROM lojas WHERE id = ?", (lid,)).fetchone()
    if r is None or not _pode_ver(r):
        abort(404)
    return render_template("market/loja.html", loja=_montar(r))


@bp.get("/market/<slug>")
def loja_fixa(slug):
    e = next((e for e in EXEMPLOS if e["slug"] == slug), None)
    if e is None:
        abort(404)
    return render_template("market/loja.html", loja=_fixa(e))


@bp.get("/market/loja/<int:lid>/foto")
def foto(lid):
    r = get_db().execute("SELECT dono, status, foto FROM lojas WHERE id = ?", (lid,)).fetchone()
    if r is None or r["foto"] is None or not _pode_ver(r):
        abort(404)
    return Response(r["foto"], mimetype="image/jpeg",
                    headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})


@bp.route("/market/minha-loja", methods=["GET", "POST"])
@requer_login
def minha_loja():
    atual = _minha_loja()
    anos = idade(g.usuario["nascimento"])
    maior = anos is not None and anos >= IDADE_MINIMA_SOCIAL
    if request.method == "GET":
        return render_template("market/minha_loja.html", loja=atual, categorias=CATEGORIAS, limites=LIMITES,
                               maior=maior, form=atual or {})
    validar_formulario()
    if not maior:
        abort(403)
    form = {campo: " ".join((request.form.get(campo) or "").split())[:limite] for campo, limite in LIMITES.items()}
    form["categoria"] = request.form.get("categoria")
    form["whatsapp"] = request.form.get("whatsapp", "").strip()
    form["instagram"] = request.form.get("instagram", "").strip()
    erros = []
    if len(form["nome"]) < 2:
        erros.append("Dá um nome pra tua loja.")
    if form["categoria"] not in CATEGORIAS_POR_ID:
        erros.append("Escolhe uma categoria.")
    if len(form["descricao"]) < 10:
        erros.append("Conta em pelo menos uma frase o que tu vende.")
    try:
        whatsapp = whatsapp_limpo(form["whatsapp"])
    except ValueError:
        whatsapp = None
        erros.append("WhatsApp inválido. Usa DDD + número, ex.: (83) 99999-9999.")
    try:
        instagram = instagram_limpo(form["instagram"])
    except ValueError:
        instagram = None
        erros.append("Instagram inválido. Usa só o @, ex.: @minhaloja.")
    if not whatsapp and not instagram and not any("inválido" in e for e in erros):
        erros.append("Coloca pelo menos um contato: WhatsApp ou Instagram.")
    arquivo = request.files.get("foto")
    nova_foto = None
    if arquivo and arquivo.filename:
        nova_foto = preparar_foto(arquivo)
        if nova_foto is None:
            erros.append("Foto inválida. Usa JPG, PNG ou WebP de até 3 MB.")
    if erros:
        for erro in erros:
            flash(erro)
        return render_template("market/minha_loja.html", loja=atual, categorias=CATEGORIAS, limites=LIMITES,
                               maior=maior, form=form), 400
    db = get_db()
    valores = (form["nome"], form["categoria"], form["descricao"], form["preco_desde"] or None, form["onde"] or None,
               whatsapp, instagram)
    if atual:
        remover = request.form.get("remover_foto") == "sim"
        db.execute("""UPDATE lojas SET nome = ?, categoria = ?, descricao = ?, preco_desde = ?, onde = ?, whatsapp = ?,
                          instagram = ?, status = 'pendente', motivo = NULL, atualizado_em = ? WHERE dono = ?""",
                   (*valores, _agora(), g.uid))
        if nova_foto is not None or remover:
            db.execute("UPDATE lojas SET foto = ? WHERE dono = ?", (nova_foto, g.uid))
        flash("Loja atualizada! Ela volta pro ar assim que a moderação revisar.")
    else:
        db.execute("""INSERT INTO lojas (nome, categoria, descricao, preco_desde, onde, whatsapp, instagram, foto, dono)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (*valores, nova_foto, g.uid))
        flash("Loja enviada! Ela aparece no PP Market assim que a moderação aprovar.")
    db.commit()
    return redirect(url_for("market.minha_loja"))


@bp.post("/market/minha-loja/apagar")
@requer_login
def apagar_loja():
    validar_formulario()
    db = get_db()
    db.execute("DELETE FROM lojas WHERE dono = ?", (g.uid,))
    db.commit()
    flash("Tua loja foi apagada do PP Market.")
    return redirect(url_for("market.vitrine"))


def lojas_pendentes() -> list:
    return [_montar(r) for r in get_db().execute(
        """SELECT l.id, l.dono, l.nome, l.categoria, l.descricao, l.preco_desde, l.onde, l.whatsapp, l.instagram,
                  l.status, l.motivo, l.criado_em, l.atualizado_em,
                  CASE WHEN l.foto IS NULL THEN 0 ELSE 1 END AS tem_foto, u.nome AS dono_nome
           FROM lojas l JOIN usuarios u ON u.id = l.dono WHERE l.status = 'pendente' ORDER BY l.id""")]


def destaques_home(limite: int = 6) -> list:
    """Lojas pro carrossel da home: as fixas primeiro, depois as aprovadas mais recentes."""
    fixas = [_fixa(e) for e in EXEMPLOS]
    for loja in fixas:
        loja["url"] = url_for("market.loja_fixa", slug=loja["slug"])
    aprovadas = [_montar(r) for r in get_db().execute(
        f"SELECT {COLUNAS} FROM lojas WHERE status = 'aprovada' ORDER BY decidido_em DESC, id DESC LIMIT ?",
        (limite,))]
    for loja in aprovadas:
        loja["url"] = url_for("market.loja", lid=loja["id"])
    from .lojista import no_ar
    destaques = [b for b in no_ar() if b["plano"] == "destaque"]
    for b in destaques:
        b["tem_foto"] = False
        b["logo_url"] = url_for("lojista.logo", bid=b["id"]) if b["tem_logo"] else None
    return (destaques + fixas + aprovadas)[:limite]
