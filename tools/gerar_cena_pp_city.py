"""Extrai do OpenStreetMap (blocos do OpenFreeMap) a área do Parque do Povo + Evaldo Cruz em metros locais."""
import glob, json, math, random
import mapbox_vector_tile
from shapely.geometry import shape, box, mapping, Polygon, MultiPolygon, LineString, MultiLineString, Point
from shapely.ops import unary_union

LAT0, LON0 = -7.2230, -35.8880          # centro entre a Pirâmide e o Evaldo Cruz
RAIO = 520                               # metros pra cada lado
KX = math.cos(math.radians(LAT0)) * 111320
KZ = 110574

def ll(x, y, tx, ty, z=14, ext=4096):
    n = 2 ** z
    lon = (tx + x / ext) / n * 360 - 180
    yy = ty + (1 - y / ext)
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return lat, lon

def metros(lat, lon):
    return ((lon - LON0) * KX, -(lat - LAT0) * KZ)   # x pro leste, z pro sul (three.js)

def converter(coords, tx, ty, tipo):
    if tipo == "Point":
        return metros(*ll(*coords, tx, ty))
    if tipo == "LineString":
        return [metros(*ll(x, y, tx, ty)) for x, y in coords]
    if tipo == "Polygon":
        return [[metros(*ll(x, y, tx, ty)) for x, y in anel] for anel in coords]
    if tipo == "MultiLineString":
        return [[metros(*ll(x, y, tx, ty)) for x, y in l] for l in coords]
    if tipo == "MultiPolygon":
        return [[[metros(*ll(x, y, tx, ty)) for x, y in anel] for anel in p] for p in coords]

area = box(-RAIO, -RAIO, RAIO, RAIO)
predios, verdes, agua, ruas, nomes, quadras, parques = [], [], [], [], [], [], []
vistos = set()
for f in sorted(glob.glob("14_*.pbf")):
    z, tx, ty = map(int, f[:-4].split("_"))
    t = mapbox_vector_tile.decode(open(f, "rb").read())
    for camada, conteudo in t.items():
        for feat in conteudo["features"]:
            g = feat["geometry"]; p = feat["properties"]
            try:
                geo = shape({"type": g["type"], "coordinates": converter(g["coordinates"], tx, ty, g["type"])})
            except Exception:
                continue
            if not geo.is_valid:
                geo = geo.buffer(0)
            geo = geo.intersection(area)
            if geo.is_empty:
                continue
            if camada == "building":
                h = p.get("render_height") or 6
                for poly in getattr(geo, "geoms", [geo]):
                    if isinstance(poly, Polygon) and poly.area > 8:
                        predios.append((poly, min(float(h), 60)))
            elif camada in ("landcover", "landuse") or (camada == "park"):
                cls = p.get("class", "")
                if cls in ("grass", "park", "wood", "forest", "garden", "recreation_ground", "pitch", "playground", "farmland", "scrub", "cemetery"):
                    verdes.append(geo)
                    if p.get("subclass") == "park":
                        parques.append(geo)
                elif cls in ("residential", "commercial", "retail", "industrial", "school", "university", "hospital"):
                    quadras.append(geo)
            elif camada == "water":
                agua.append(geo)
            elif camada == "transportation" and g["type"] in ("LineString", "MultiLineString"):
                cls = p.get("class", "")
                largura = {"motorway": 14, "trunk": 12, "primary": 11, "secondary": 9, "tertiary": 8, "minor": 6,
                           "service": 4, "path": 2.2, "track": 3}.get(cls)
                if largura:
                    ruas.append((geo, largura, cls))
            elif camada == "poi" and g["type"] == "Point":
                nome = p.get("name")
                if nome and (nome, p.get("class")) not in vistos:
                    vistos.add((nome, p.get("class")))
                    nomes.append({"nome": nome, "classe": p.get("class"), "x": round(geo.x, 1), "z": round(geo.y, 1)})

def aneis(geo):
    out = []
    for poly in getattr(geo, "geoms", [geo]):
        if isinstance(poly, Polygon) and poly.area > 4:
            poly = poly.simplify(0.4)
            out.append([[[round(x, 1), round(y, 1)] for x, y in poly.exterior.coords[:-1]]] +
                       [[[round(x, 1), round(y, 1)] for x, y in i.coords[:-1]] for i in poly.interiors])
    return out

def linhas(geo):
    out = []
    for l in getattr(geo, "geoms", [geo]):
        if isinstance(l, LineString) and l.length > 1:
            out.append([[round(x, 1), round(y, 1)] for x, y in l.simplify(0.5).coords])
    return out

# O Parque do Povo é um pátio calçado, não gramado: o OSM marca como parque, então separamos
# o parque que contém o ponto "Parque do Povo" e ele vira chão de pedra (sem árvores).
pp = next((n for n in nomes if n["nome"] == "Parque do Povo"), None)
patio = None
if pp:
    alvo = Point(pp["x"], pp["z"])
    pedacos = [g for g in parques if g.buffer(0).contains(alvo)]
    if pedacos:
        patio = unary_union([g.buffer(0) for g in pedacos])
        verdes = [g.buffer(0).difference(patio) for g in verdes]

# predios repetidos nas bordas dos blocos: une por sobreposição
predios_unicos = {}
for poly, h in predios:
    chave = (round(poly.centroid.x), round(poly.centroid.y), round(poly.area))
    predios_unicos[chave] = (poly, h)
cena = {
    "centro": {"lat": LAT0, "lon": LON0}, "raio": RAIO, "kx": KX, "kz": KZ,
    "verdes": aneis(unary_union(verdes)) if verdes else [],
    "quadras": aneis(unary_union(quadras)) if quadras else [],
    "agua": aneis(unary_union(agua)) if agua else [],
    "patios": aneis(patio) if patio is not None else [],
    "predios": [{"h": round(h, 1), "a": a} for poly, h in predios_unicos.values() for a in aneis(poly)],
    "ruas": [], "nomes": nomes,
    "fonte": "© OpenStreetMap (dados ODbL) via OpenFreeMap / OpenMapTiles",
}
por_largura = {}
for geo, largura, cls in ruas:
    por_largura.setdefault((largura, cls), []).append(geo)
for (largura, cls), geos in por_largura.items():
    for l in linhas(unary_union(geos)):
        cena["ruas"].append({"l": largura, "c": cls, "p": l})
# Quarteirões: áreas fechadas entre as ruas (menos parques, água e áreas abertas) viram blocos baixos.
from shapely.ops import polygonize
import hashlib
todas = unary_union([geo for geo, largura, cls in ruas if cls not in ("path", "track")] + [area.exterior])
livres = unary_union(verdes + agua + ([patio] if patio is not None else [])) if (verdes or agua) else None
prediosu = unary_union([p for p, h in predios_unicos.values()]) if predios_unicos else None
quarteiroes = []
for bloco in polygonize(todas):
    if bloco.area < 150 or bloco.area > 60000:
        continue
    if livres is not None and bloco.intersection(livres).area > 0.35 * bloco.area:
        continue
    # pedaço pequeno e fino (cunha entre ruas) ou grudado num parque/pátio é rua/calçada, não quarteirão
    compacto = 4 * math.pi * bloco.area / (bloco.length ** 2)
    if bloco.area < 4000 and compacto < 0.6:
        continue
    if livres is not None and bloco.area < 6000 and bloco.distance(livres) < 12:
        continue
    miolo = bloco.buffer(-5, join_style=2)   # recuo da calçada
    if miolo.is_empty or miolo.area < 60:
        continue
    if prediosu is not None:
        miolo = miolo.difference(prediosu.buffer(1))
    # casario: lotes de ~8 m de frente ao longo da rua, ~14 m de fundo, quintal livre no meio
    import random
    rnd = random.Random(f"{bloco.centroid.x:.0f},{bloco.centroid.y:.0f}")
    rect = miolo.minimum_rotated_rectangle
    xs, ys = rect.exterior.coords.xy
    ang = math.atan2(ys[1] - ys[0], xs[1] - xs[0])
    from shapely import affinity
    reto = affinity.rotate(miolo, -ang, origin=(0, 0), use_radians=True)
    faixa = reto.difference(reto.buffer(-14, join_style=2))   # só a beirada do quarteirão
    minx, miny, maxx, maxy = reto.bounds
    y = miny
    while y < maxy:
        x = minx
        while x < maxx:
            frente = rnd.uniform(6, 11)
            lote = box(x + 0.4, y + 0.4, x + frente - 0.4, y + 14 - 0.4).intersection(faixa)
            if not lote.is_empty and lote.area > 18:
                lote = affinity.rotate(lote, ang, origin=(0, 0), use_radians=True)
                h = rnd.choice([3.5, 3.5, 4, 4.5, 6.5, 7, 9])   # térreo, alguns sobrados
                for a in aneis(lote):
                    quarteiroes.append({"h": h, "a": a})
            x += frente
        y += 14
cena["quarteiroes"] = quarteiroes
# Lugares do dia a dia (OSM, classe do POI -> categoria do mapa)
CATEGORIAS = {
    "comer": {"restaurant", "fast_food", "cafe", "bakery", "ice_cream", "food_court"},
    "beber": {"bar", "pub", "beer", "biergarten", "alcohol_shop"},
    "saude": {"pharmacy", "hospital", "clinic", "doctors"},
    "cultura": {"theatre", "cinema", "museum", "art_gallery", "arts_centre"},
    "servicos": {"fuel", "parking", "bank", "atm", "bus", "bus_stop", "taxi"},
}
lugares = []
for n in nomes:
    cat = next((k for k, cls in CATEGORIAS.items() if n["classe"] in cls), None)
    if cat and n["nome"] not in ("Quadrilhódromo",):
        lugares.append({**n, "cat": cat})
cena["lugares"] = lugares
# Viaduto: os caminhos entre o Evaldo Cruz e o Parque do Povo passam por baixo da avenida.
# O OSM não marca a passagem; os pontos abaixo são onde esses caminhos cruzam a avenida.
PASSAGENS = []  # sem viaduto: a avenida passa no chão (deixe vazio)
ANG_AVENIDA = -36  # graus, direção da avenida nesse trecho (no plano x/z da cena)
cena["passagens"] = [{"x": round(metros(lat, lon)[0], 1), "z": round(metros(lat, lon)[1], 1), "ang": ANG_AVENIDA}
                     for lat, lon in PASSAGENS]
cena["nomes"] = [n for n in nomes if n["classe"] in ("park", "attraction", "theatre", "museum", "place_of_worship", "garden")
                 or n["nome"] == "Quadrilhódromo"]
# Ajustes do viaduto (ilhas de grama e Evaldo até o vão): só se houver PASSAGENS
if cena["passagens"]:
    # A ilha de grama entre a rua do Evaldo e a avenida fica, mas menor: some só o pedaço
    # encostado no viaduto (até ~11 m do eixo da avenida), pra rua emendar direto nele.
    from shapely.geometry import LineString as _LS
    _ang = math.radians(cena["passagens"][0]["ang"])
    _cx = sum(p["x"] for p in cena["passagens"]) / len(cena["passagens"])
    _cz = sum(p["z"] for p in cena["passagens"]) / len(cena["passagens"])
    _eixo = _LS([(_cx - 40 * math.cos(_ang), _cz - 40 * math.sin(_ang)), (_cx + 40 * math.cos(_ang), _cz + 40 * math.sin(_ang))])
    _corte = _eixo.buffer(11, cap_style=2)
    _novos = []
    for v in cena["verdes"]:
        P = Polygon(v[0], v[1:])
        if P.area < 300 and P.intersects(_corte):
            P = P.difference(_corte)
            _novos += aneis(P) if not P.is_empty else []
        else:
            _novos.append(v)
    cena["verdes"] = _novos
    cena["asfalto_extra"] = []
    # O vão do viaduto liga os dois parques: o Evaldo Cruz vai até a beirada do viaduto (menos onde passa a
    # rua lateral, que sobe pra avenida) e o portão dele fica na saída do vão.
    _ev = next((n for n in cena["nomes"] if n["nome"] == "Parque Evaldo Cruz"), None)
    if _ev:
        _ux, _uz = math.cos(_ang), math.sin(_ang)
        def _pt(al, ac):
            return (_cx + al * _ux - ac * _uz, _cz + al * _uz + ac * _ux)
        _lado = -1 if (-(_ev["x"] - _cx) * _uz + (_ev["z"] - _cz) * _ux) < 0 else 1
        _D = 15  # o viaduto fica 15 m adiante do meio das passagens, entre os dois cruzamentos (igual ao app)
        _faixa = Polygon([_pt(_D - 8, _lado * 7.5), _pt(_D + 8, _lado * 7.5), _pt(_D + 8, _lado * 16), _pt(_D - 8, _lado * 16)])
        _vias = unary_union([LineString(r["p"]).buffer(r["l"] / 2 + 1.6) for r in cena["ruas"]
                             if r["c"] not in ("path", "track") and len(r["p"]) > 1])
        _novos = []
        for v in cena["verdes"]:
            P = Polygon(v[0], v[1:])
            if P.contains(Point(_ev["x"], _ev["z"])):
                P = unary_union([P, _faixa.difference(_vias)]).buffer(0.3).buffer(-0.3)
                P = max(getattr(P, "geoms", [P]), key=lambda g: g.area)
                _novos += aneis(P)
            else:
                _novos.append(v)
        cena["verdes"] = _novos
        _px, _pz = _pt(_D, _lado * 7.5)
        cena["portoes_evaldo"] = [[round(_px, 1), round(_pz, 1)]]
# Nomes das ruas (camada transportation_name do OSM), juntando os pedaços de cada nome
_nomes_ruas = {}
for f in sorted(glob.glob("14_*.pbf")):
    z, tx, ty = map(int, f[:-4].split("_"))
    t = mapbox_vector_tile.decode(open(f, "rb").read())
    for feat in t.get("transportation_name", {}).get("features", []):
        nome = feat["properties"].get("name")
        g = feat["geometry"]
        if not nome or g["type"] not in ("LineString", "MultiLineString"):
            continue
        geo = shape({"type": g["type"], "coordinates": converter(g["coordinates"], tx, ty, g["type"])}).intersection(area)
        if not geo.is_empty:
            _nomes_ruas.setdefault(nome, []).append(geo)
cena["nomes_ruas"] = [{"n": nome, "p": linhas(unary_union(geos))} for nome, geos in _nomes_ruas.items()]
# Túnel de pedestres por baixo da avenida, entre o Parque do Povo e o Evaldo Cruz (marcado com etiqueta)
_tun = [metros(-7.222430, -35.888561), metros(-7.222213, -35.888272)]
cena["tunel"] = {"x": round(sum(p[0] for p in _tun) / 2, 1), "z": round(sum(p[1] for p in _tun) / 2, 1)}
json.dump(cena, open("cena.json", "w"), ensure_ascii=False, separators=(",", ":"))
print({k: len(v) for k, v in cena.items() if isinstance(v, list)})
import os; print(os.path.getsize("cena.json") // 1024, "KB")
for n in nomes: print(n)
