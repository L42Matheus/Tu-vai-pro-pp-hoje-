// PP City em 3D: maquete do Parque do Povo e arredores, montada com as formas reais do OpenStreetMap
// (app/dados_pp_city/cena.json, gerado por tools/gerar_cena_pp_city.py). Estilo do mapa-eac.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { mergeGeometries } from 'three/addons/BufferGeometryUtils.js';
import * as V from './pp-city/visual.js';

const area = document.querySelector('.pp-city');
const caixa = document.getElementById('pp-city-mapa');
const admin = area.dataset.admin === 'sim';
const logado = area.dataset.logado === 'sim';
const motivos = JSON.parse(area.dataset.motivos || '{}');
const aviso = area.querySelector('.pp-city-aviso');
const CORES = {
  ceu: 0x2a2147, chao: 0xcdb892, patio: 0xc9c6c0, quarteirao: 0xf3e6cd, verde: 0x3fae6a, agua: 0x3d8bfd,
  rua: 0x4f467c, caminho: 0xd8c49c, piramide: 0xffc73a, tronco: 0x7a4a2a, copa: 0x2f8f55,
  predios: [0xf2d7a6, 0xe9b97a, 0xd9a0c0, 0xa7c7e7, 0xf0c987, 0xc5e1a5],
};

let cena3d, camera, renderer, controles, conv, inicial;
const clicaveis = [];
const VELOCIDADE_ARRASTE = 1.4;
const marcadores = new Map();
// lugares do dia a dia que vêm do OSM (categoria -> emoji, nome); serviços começa escondido pra não poluir
const LUGARES = { comer: ['🍽️', 'Comer'], beber: ['🍺', 'Beber'], farmacia: ['💊', 'Farmácia e clínica'], cultura: ['🎭', 'Cultura'],
                  servicos: ['🅿️', 'Serviços'], saude: ['⛑️', 'Saúde'],
                  transporte: ['🚌', 'Parada de transporte'] };
let tiposSelecionados = [];
const TERMINAL = 'Terminal de Integração';
const chaoPlano = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
// Pátio rebaixado (com laje da avenida na beira): desligado. Com PATIO_Y = 0 o pátio fica no nível
// da rua e os caminhos dele emendam direto no Evaldo Cruz pela faixa de pedestre.
const PATIO_REBAIXADO = false;
const PATIO_Y = PATIO_REBAIXADO ? -3.2 : 0;
const patioPlano = new THREE.Plane(new THREE.Vector3(0, 1, 0), -PATIO_Y);
let noPatio = () => false;
let rebaixo = null;

function forma(anel, buracos = []) {
  const s = new THREE.Shape(anel.map(([x, z]) => new THREE.Vector2(x, -z)));
  for (const b of buracos) s.holes.push(new THREE.Path(b.map(([x, z]) => new THREE.Vector2(x, -z))));
  return s;
}

function plano(poligonos, cor, y) {
  const geos = [];
  for (const [anel, ...buracos] of poligonos) {
    const g = new THREE.ShapeGeometry(forma(anel, buracos));
    g.rotateX(-Math.PI / 2);
    g.translate(0, y, 0);
    geos.push(g);
  }
  if (!geos.length) return null;
  const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshLambertMaterial({ color: cor }));
  m.receiveShadow = true;
  return m;
}

function dentro([x, z], anel) {
  let d = false;
  for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) {
    const [xi, zi] = anel[i], [xj, zj] = anel[j];
    if ((zi > z) !== (zj > z) && x < (xj - xi) * (z - zi) / (zj - zi) + xi) d = !d;
  }
  return d;
}

function arvores(verdes) {
  const pontos = [];
  let semente = 7;
  const sorte = () => (semente = (semente * 16807) % 2147483647) / 2147483647;
  for (const [anel] of verdes) {
    const xs = anel.map(p => p[0]), zs = anel.map(p => p[1]);
    const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
    for (let x = x0; x < x1; x += 14) for (let z = z0; z < z1; z += 14) {
      const p = [x + sorte() * 9, z + sorte() * 9];
      if (sorte() < 0.55 && dentro(p, anel)) pontos.push(p);
    }
  }
  return V.arvores(pontos);
}

// A Pirâmide do Parque do Povo: telhado de metal em pirâmide, baixo e largo, aberto por baixo (salão de dança),
// com torres de refletor em volta.
// Pirâmide do Parque do Povo, nas medidas do contorno do OSM: retângulo ~44 x 30 m girado ~31°,
// com o lado comprido paralelo à rua de cima (noroeste). O chão em volta é rebaixado: da calçada
// dessa rua desce uma escada (onde o OSM marca os degraus) até o nível do salão.
const PIR = { comp: 44, larg: 30, giro: THREE.MathUtils.degToRad(31), fundo: 2.6, beirada: 4.5, alto: 16 };
// área rebaixada no sistema da Pirâmide: x de -BX a BX; z da rua (NORTE) até o fundo (SUL)
const PIR_BX = 24, PIR_NORTE = -28, PIR_SUL = 13, PIR_ESCADA_FIM = -22;

function paraMundo(x, z, lx, lz) {
  const c = Math.cos(PIR.giro), s = Math.sin(PIR.giro);
  return [x + lx * c + lz * s, z - lx * s + lz * c];
}

function contornoBuraco(x, z) {
  return [[-PIR_BX, PIR_NORTE], [PIR_BX, PIR_NORTE], [PIR_BX, PIR_SUL], [-PIR_BX, PIR_SUL]]
    .map(([lx, lz]) => paraMundo(x, z, lx, lz));
}

function piramide(x, z) {
  const g = new THREE.Group();
  const LX = PIR.comp, LZ = PIR.larg, EAVE = PIR.beirada, ALTO = PIR.alto, FUNDO = PIR.fundo;
  const BX = PIR_BX, N = PIR_NORTE, SUL = PIR_SUL, FIM = PIR_ESCADA_FIM;
  const creme = new THREE.MeshLambertMaterial({ color: 0xe9d9b8 });
  const concreto = new THREE.MeshLambertMaterial({ color: 0xbdb3a6 });
  // chão rebaixado (salão e o largo na frente dele)
  const piso = new THREE.Mesh(new THREE.BoxGeometry(BX * 2, 0.3, SUL - N), new THREE.MeshLambertMaterial({ color: 0x8f8798 }));
  piso.position.set(0, -FUNDO - 0.15, (SUL + N) / 2); piso.receiveShadow = true; g.add(piso);
  const salao = new THREE.Mesh(new THREE.BoxGeometry(LX - 4, 0.05, LZ - 4), new THREE.MeshLambertMaterial({ color: 0x4a4458 }));
  salao.position.set(0, -FUNDO + 0.03, 0); salao.receiveShadow = true; g.add(salao);
  for (const [dx, dz, w, d] of [[0, SUL, BX * 2, 0.4], [BX, (SUL + N) / 2, 0.4, SUL - N], [-BX, (SUL + N) / 2, 0.4, SUL - N]]) {
    const parede = new THREE.Mesh(new THREE.BoxGeometry(w, FUNDO, d), concreto);
    parede.position.set(dx, -FUNDO / 2, dz); parede.receiveShadow = true; g.add(parede);
  }
  // escada azul com borda amarela descendo da calçada da rua, no comprimento todo
  const azul = new THREE.MeshLambertMaterial({ color: 0x3a64c8 });
  const amarelo = new THREE.MeshLambertMaterial({ color: 0xf0c94a });
  const DEGRAUS = 9, PISADA = (FIM - N) / DEGRAUS, LARG = BX * 2 - 0.4;
  for (let i = 0; i < DEGRAUS; i++) {
    const topo = -(i + 1) * FUNDO / DEGRAUS;
    const degrau = new THREE.Mesh(new THREE.BoxGeometry(LARG, topo + FUNDO + 0.01, PISADA), azul);
    degrau.position.set(0, (topo - FUNDO) / 2, N + PISADA * (i + 0.5));
    degrau.receiveShadow = true;
    const borda = new THREE.Mesh(new THREE.BoxGeometry(LARG, 0.08, 0.2), amarelo);
    borda.position.set(0, topo + 0.04, N + PISADA * i + 0.1);
    g.add(degrau, borda);
  }
  // telhado de metal ondulado em pirâmide retangular
  const ondas = document.createElement('canvas'); ondas.width = 64; ondas.height = 8;
  const ctx = ondas.getContext('2d');
  for (let i = 0; i < 64; i++) { const v = 210 + Math.round(Math.sin(i / 64 * Math.PI * 16) * 30); ctx.fillStyle = `rgb(${v},${v},${v + 6})`; ctx.fillRect(i, 0, 1, 8); }
  const texOndas = new THREE.CanvasTexture(ondas); texOndas.wrapS = texOndas.wrapT = THREE.RepeatWrapping; texOndas.repeat.set(3, 1);
  const lado = 10;  // cone quadrado de lado 10, esticado pras medidas reais
  const cone = new THREE.Mesh(new THREE.ConeGeometry(lado / Math.SQRT2, 1, 4, 1, true),
    new THREE.MeshLambertMaterial({ map: texOndas, color: 0xf2f2f6, side: THREE.DoubleSide, flatShading: true,
                                    emissive: 0x2a2030, emissiveIntensity: 0.35 }));
  cone.rotation.y = Math.PI / 4;
  cone.castShadow = true; cone.receiveShadow = true;
  const telhado = new THREE.Group();
  telhado.add(cone);
  telhado.scale.set(LX / lado, ALTO - EAVE, LZ / lado);
  telhado.position.y = EAVE + (ALTO - EAVE) / 2;
  g.add(telhado);
  // treliça da beirada e pilares
  const viga = new THREE.MeshLambertMaterial({ color: 0x6f6a7e });
  for (const [dx, dz, w, d] of [[0, LZ / 2, LX, 0.6], [0, -LZ / 2, LX, 0.6], [LX / 2, 0, 0.6, LZ], [-LX / 2, 0, 0.6, LZ]]) {
    const v = new THREE.Mesh(new THREE.BoxGeometry(w, 0.9, d), viga); v.position.set(dx, EAVE - 0.3, dz); g.add(v);
  }
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
    const pilar = new THREE.Mesh(new THREE.BoxGeometry(1.6, EAVE, 1.6), creme);
    pilar.position.set(sx * (LX / 2 - 1), EAVE / 2, sz * (LZ / 2 - 1)); pilar.castShadow = true; g.add(pilar);
  }
  // torres de refletor nas pontas
  for (const [tx, tz] of [[-LX / 2 - 6, LZ / 2 + 4], [LX / 2 + 6, LZ / 2 + 4]]) {
    const torre = new THREE.Mesh(new THREE.BoxGeometry(1, 26, 1), viga); torre.position.set(tx, 13, tz); g.add(torre);
    const refletor = new THREE.Mesh(new THREE.BoxGeometry(5, 3.5, 0.8),
      new THREE.MeshLambertMaterial({ color: 0xfff6d8, emissive: 0xfff1c0, emissiveIntensity: 1 }));
    refletor.position.set(tx, 26, tz); g.add(refletor);
  }
  g.rotation.y = PIR.giro;
  g.position.set(x, 0, z);
  return g;
}

function rotulo(texto, x, z, alto = false, altura = null, escala = 1) {
  const c = document.createElement('canvas');
  const ctx = c.getContext('2d');
  const fonte = '600 44px "DM Sans", system-ui, sans-serif';
  ctx.font = fonte;
  const w = Math.ceil(ctx.measureText(texto).width) + 40;
  c.width = w; c.height = 72;
  ctx.font = fonte;
  ctx.fillStyle = 'rgba(22,17,43,.82)';
  ctx.beginPath(); ctx.roundRect(0, 0, w, 72, 36); ctx.fill();
  ctx.fillStyle = alto ? '#ffc73a' : '#ffffff';
  ctx.textBaseline = 'middle';
  ctx.fillText(texto, 20, 38);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  // tamanho fixo na tela (não cresce de perto nem some de longe)
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true, sizeAttenuation: false }));
  const altura_tela = (alto ? 0.026 : 0.021) * escala;
  s.scale.set(altura_tela * w / 72, altura_tela, 1);
  s.position.set(x, altura ?? (alto ? 34 : 22), z);
  s.renderOrder = 10;
  return s;
}

function montar(dados) {
  conv = {
    paraCena: (lat, lon) => [(lon - dados.centro.lon) * dados.kx, -(lat - dados.centro.lat) * dados.kz],
    paraLatLon: (x, z) => ({ lat: dados.centro.lat - z / dados.kz, lon: dados.centro.lon + x / dados.kx }),
  };
  cena3d = new THREE.Scene();
  V.ceu(cena3d);
  const r = dados.raio;
  // buraco no chão e no pátio onde fica o salão rebaixado da Pirâmide
  const pirB = dados.nomes.find(n => n.nome === 'Pirâmide do Parque do Povo');
  const buraco = pirB ? contornoBuraco(pirB.x, pirB.z) : null;
  const temBuraco = (anel) => buraco && buraco.every(p => dentro(p, anel));
  const patioAnel = dados.patios?.[0]?.[0];
  noPatio = (pt) => !!patioAnel && dentro(pt, patioAnel);
  const chao = plano([[[[-r, -r], [r, -r], [r, r], [-r, r]], ...(patioAnel && PATIO_REBAIXADO ? [patioAnel] : buraco ? [buraco] : [])]], CORES.chao, 0);
  cena3d.add(chao);
  rebaixo = new THREE.Group();
  rebaixo.position.y = PATIO_Y;
  cena3d.add(rebaixo);
  const patios = (dados.patios || []).map(([anel, ...furos]) => temBuraco(anel) ? [anel, ...furos, buraco] : [anel, ...furos]);
  [plano(dados.quadras, 0x8a7a6a, 0.03), plano(dados.verdes, CORES.verde, 0.06), V.agua(dados.agua, forma, 0.09)]
    .filter(Boolean).forEach(m => cena3d.add(m));
  { const piso = V.pisoPatio(patios, forma, 0.07); if (piso) rebaixo.add(piso); }
  if (patioAnel && PATIO_REBAIXADO) {
    // beira do pátio: laje com pilares onde encosta na avenida, muro de arrimo no resto
    // só a avenida entre o pátio e o Evaldo Cruz (Av. Mal. Floriano Peixoto) tem a laje com pilares
    const ev0 = dados.nomes.find(n => n.nome === 'Parque Evaldo Cruz');
    const avenidas = dados.ruas.filter(r => (r.c === 'primary' || r.c === 'trunk') && ev0
      && r.p.some(([x, z]) => Math.hypot(x - ev0.x, z - ev0.z) < 160));
    const pertoAvenida = (x, z) => avenidas.some(r => r.p.some((pt, i) => {
      if (!i) return false;
      const [ax, az] = r.p[i - 1], [bx, bz] = pt, dx = bx - ax, dz = bz - az;
      const t = Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz || 1)));
      return Math.hypot(ax + dx * t - x, az + dz * t - z) < r.l / 2 + 6;
    }));
    cena3d.add(V.beiraPatio(patioAnel, PATIO_Y, pertoAvenida));
  }
  // caminhos do OSM que caem dentro do salão rebaixado ficariam flutuando: saem
  // (inclui a faixa da escada até a rua, onde o OSM desenha os degraus como linha)
  const naPiramide = ([wx, wz]) => {
    if (!pirB) return false;
    const c = Math.cos(PIR.giro), sn = Math.sin(PIR.giro), dx = wx - pirB.x, dz = wz - pirB.z;
    const lx = dx * c - dz * sn, lz = dx * sn + dz * c;  // volta pro sistema da Pirâmide
    return Math.abs(lx) < PIR_BX + 1 && lz > PIR_NORTE - 1 && lz < PIR_SUL + 1;
  };
  // caminhos que atravessam a avenida no viaduto passam por baixo: não desenha por cima do asfalto
  const passagens = dados.passagens || [];
  // só os caminhos que cruzam a avenida embaixo do vão somem; os outros atravessam no chão
  const pertoDoViaduto = (r) => passagens.filter(v => !VC || Math.abs((v.x - VC.x) * VC.ux + (v.z - VC.z) * VC.uz) < VIA.vao / 2 + VIA.rampa)
    .some(v => r.p.some((pt, i) => {
    if (i === 0) return false;
    const [ax, az] = r.p[i - 1], [bx, bz] = pt, dx = bx - ax, dz = bz - az;
    const t = Math.max(0, Math.min(1, ((v.x - ax) * dx + (v.z - az) * dz) / (dx * dx + dz * dz || 1)));
    return Math.hypot(ax + dx * t - v.x, az + dz * t - v.z) < 4;
  }));
  { const ilhas = plano(dados.asfalto_extra || [], 0x3a3452, 0.12); if (ilhas) cena3d.add(ilhas); }
  // no trecho do viaduto a avenida passa por cima: o pedaço dela no chão (embaixo do tabuleiro e das rampas) sai
  // viaduto comprido na beira do pátio, do cruzamento da esquerda até antes da rua que sobe pro norte (que emenda no chão)
  const VIA = { vao: 58, rampa: 6, alto: 3.2, larg: 15, desloc: -41 };
  let sobViaduto = () => false;
  let VC = null;
  if (passagens.length) {
    const va = THREE.MathUtils.degToRad(passagens[0].ang), ux = Math.cos(va), uz = Math.sin(va);
    const px = passagens.reduce((a, v) => a + v.x, 0) / passagens.length, pz = passagens.reduce((a, v) => a + v.z, 0) / passagens.length;
    VC = { x: px + ux * VIA.desloc, z: pz + uz * VIA.desloc, ux, uz };
    const vx = VC.x, vz = VC.z;
    sobViaduto = ([x, z]) => Math.abs((x - vx) * ux + (z - vz) * uz) < VIA.vao / 2 + VIA.rampa
                          && Math.abs(-(x - vx) * uz + (z - vz) * ux) < VIA.larg / 2;
  }
  const recortar = (r) => {   // divide a rua em pedaços fora do viaduto (amostra a cada 1 m)
    const pedacos = [];
    let atual = [];
    for (let i = 0; i < r.p.length - 1; i++) {
      const [ax, az] = r.p[i], [bx, bz] = r.p[i + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az)));
      for (let k = 0; k <= n; k++) {
        if (k === 0 && i > 0) continue;
        const pt = [ax + (bx - ax) * k / n, az + (bz - az) * k / n];
        if (sobViaduto(pt)) { if (atual.length > 1) pedacos.push(atual); atual = []; } else atual.push(pt);
      }
    }
    if (atual.length > 1) pedacos.push(atual);
    return pedacos.map(p => ({ ...r, p }));
  };
  const listaRuas = dados.ruas
    .filter(r => !(r.c === 'path' || r.c === 'track') || !(r.p.some(naPiramide) || pertoDoViaduto(r)))
    .flatMap(r => (r.c === 'path' || r.c === 'track' || !r.p.some(sobViaduto)) ? [r] : recortar(r));
  const doPatio = (r) => (r.c === 'path' || r.c === 'track' || r.c === 'service') && r.p.filter(noPatio).length > r.p.length / 2;
  cena3d.add(V.ruas(listaRuas.filter(r => !doPatio(r))));
  // faixas de pedestre onde um caminho do OSM atravessa uma rua (fora do pátio)
  {
    const vias = listaRuas.filter(r => r.c !== 'path' && r.c !== 'track' && r.c !== 'service' && r.l >= 6);
    const caminhos = dados.ruas.filter(r => r.c === 'path');
    const cruz = [];
    const corta = (a, b, c, d) => {
      const den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0]);
      if (Math.abs(den) < 1e-9) return null;
      const t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den;
      const u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den;
      return t >= 0 && t <= 1 && u >= 0 && u <= 1 ? [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t] : null;
    };
    for (const v of vias) for (let i = 1; i < v.p.length; i++) {
      const a = v.p[i - 1], b = v.p[i], len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
      for (const c of caminhos) for (let j = 1; j < c.p.length; j++) {
        const pt = corta(a, b, c.p[j - 1], c.p[j]);
        if (!pt || noPatio(pt) || cruz.some(k => Math.hypot(k.x - pt[0], k.z - pt[1]) < 6)) continue;
        cruz.push({ x: pt[0], z: pt[1], ux: (b[0] - a[0]) / len, uz: (b[1] - a[1]) / len, largura: v.l });
      }
    }
    if (cruz.length) cena3d.add(V.faixasPedestre(cruz));
  }
  rebaixo.add(V.ruas(listaRuas.filter(doPatio)));
  if (VC) {
    const mx = VC.x, mz = VC.z;
    // de que lado do viaduto fica o Evaldo Cruz (é ali que a grade passa por cima)
    const ev = dados.nomes.find(n => n.nome === 'Parque Evaldo Cruz');
    const th = -THREE.MathUtils.degToRad(passagens[0].ang);
    const ladoGrade = ev ? Math.sign((ev.x - mx) * Math.sin(th) + (ev.z - mz) * Math.cos(th)) : 0;
    cena3d.add(V.viaduto(mx, mz, passagens[0].ang, { ...VIA, ladoGrade }));
    // ruas que encontram a avenida no trecho do viaduto chegam por cima, não passam por baixo
    const ang = THREE.MathUtils.degToRad(passagens[0].ang), ux = Math.cos(ang), uz = Math.sin(ang);
    const feitos = new Set();
    for (const rua of dados.ruas) {
      if (rua.c === 'path' || rua.c === 'track') continue;
      rua.p.forEach(([x, z], i) => {
        const along = (x - mx) * ux + (z - mz) * uz, across = -(x - mx) * uz + (z - mz) * ux;
        if (Math.abs(across) > 3 || Math.abs(along) > VIA.vao / 2 + VIA.rampa) return;
        const h = Math.abs(along) <= VIA.vao / 2 ? VIA.alto : VIA.alto * (1 - (Math.abs(along) - VIA.vao / 2) / VIA.rampa);
        if (h < 0.4) return;
        for (const j of [i - 1, i + 1]) {
          const viz = rua.p[j];
          if (!viz) continue;
          const dx = viz[0] - x, dz = viz[1] - z, n = Math.hypot(dx, dz);
          if (Math.abs((dx * ux + dz * uz) / n) > 0.97) continue;  // é a própria avenida
          const chave = `${Math.round(x)},${Math.round(z)},${Math.round(dx / n * 10)},${Math.round(dz / n * 10)}`;
          if (feitos.has(chave)) continue;
          feitos.add(chave);
          // rua chegando em diagonal: a beira do tabuleiro fica mais longe ao longo dela
          const seno = Math.max(0.35, Math.abs((-dx * uz + dz * ux) / n));
          cena3d.add(V.acessoViaduto(x, z, dx / n, dz / n, h, rua.l, (VIA.larg / 2) / seno, VIA.rampa / VIA.alto));
        }
      });
    }
    cena3d.add(rotulo('Viaduto', mx, mz, false, 12));
  }
  // casas baixas: paredes claras, telhado de barro, janelas pequenas
  // quarteirões: casario baixo, paredes claras e teto de laje/telha em tons quentes, sem janelas
  const CASARIO = { cores: [0xf4e7d2, 0xefdcc0, 0xf6ead9, 0xe9d5bd, 0xf2e1cf],
                    telhados: [0xd98f6a, 0xcf8461, 0xe2a37f, 0xc9a58c, 0xe6cdb5] };
  cena3d.add(V.construcoes(dados.quarteiroes, { ...CASARIO, forma }));
  // (sem o contorno da própria Pirâmide que vem do OSM: ela é modelada à parte)
  const pirOsm = dados.nomes.find(n => n.nome === 'Pirâmide do Parque do Povo');
  const longeDaPiramide = (p) => !pirOsm || p.a[0].reduce((acc, [x, z]) => acc + Math.hypot(x - pirOsm.x, z - pirOsm.z), 0) / p.a[0].length > 30;
  const centro = (p) => [p.a[0].reduce((a, q) => a + q[0], 0) / p.a[0].length, p.a[0].reduce((a, q) => a + q[1], 0) / p.a[0].length];
  rebaixo.add(V.construcoes(dados.predios.filter(longeDaPiramide).filter(p => noPatio(centro(p))), { cores: [0xf4e7d2], telhados: [0xc9a58c], forma }));
  const construcoesOsm = dados.predios.filter(longeDaPiramide).filter(p => !noPatio(centro(p)));
  // casas e lojas baixas: mesmo casario, sem janelas
  cena3d.add(V.construcoes(construcoesOsm.filter(p => p.h < 10), { ...CASARIO, forma }));
  // prédios altos: tons pastel, grade de janelas com poucas acesas
  cena3d.add(V.construcoes(construcoesOsm.filter(p => p.h >= 10), {
    cores: [0xdfe6f2, 0xf0dfe6, 0xe6efe0, 0xf3ead8, 0xe4def0], telhados: [0xb9b6c4, 0xc4c0cc],
    colunas: 8, linhas: 8, chance: 0.2, metrosX: 24, metrosY: 24, forma, janelas: true }));
  cena3d.add(arvores(dados.verdes));
  // grade em volta do Parque Evaldo Cruz, com portões onde os caminhos entram
  const evaldo = dados.nomes.find(n => n.nome === 'Parque Evaldo Cruz');
  const cerca = evaldo && dados.verdes.map(v => v[0]).filter(a => dentro([evaldo.x, evaldo.z], a))
    .sort((a, b) => b.length - a.length)[0];
  if (cerca) {
    const portoes = [];
    for (const r of dados.ruas) {
      if (r.c !== 'path' && r.c !== 'track') continue;
      for (let i = 1; i < r.p.length; i++) {
        const dA = dentro(r.p[i - 1], cerca), dB = dentro(r.p[i], cerca);
        if (dA !== dB) portoes.push([(r.p[i - 1][0] + r.p[i][0]) / 2, (r.p[i - 1][1] + r.p[i][1]) / 2]);
      }
    }
    const perto = (x, z) => sobViaduto([x, z]) || (VC && (() => {
      const vx = VC.x, vz = VC.z, ux = VC.ux, uz = VC.uz;
      return Math.abs((x - vx) * ux + (z - vz) * uz) < VIA.vao / 2 + 1 && Math.abs(-(x - vx) * uz + (z - vz) * ux) < VIA.larg / 2 + 10;
    })());
    cena3d.add(V.grade(cerca, [...portoes, ...(dados.portoes_evaldo || [])], { pular: perto }));
  }
  const pir = dados.nomes.find(n => n.nome === 'Pirâmide do Parque do Povo');
  if (pir) {
    const p3d = piramide(pir.x, pir.z);
    p3d.userData = { painel: 'noite' };
    clicaveis.push(p3d);
    rebaixo.add(p3d);
  }
  rebaixo.add(V.bandeirinhas(patios, pir ? [[pir.x, pir.z, 45]] : []));
  rebaixo.add(V.baloes(patios));
  // Só os nomes que ajudam a se achar; cada um numa altura pra não encavalar
  const nomes = {
    'Pirâmide do Parque do Povo': ['Pirâmide', 32], 'Parque do Povo': ['Parque do Povo', 26],
    'Parque Evaldo Cruz': ['Parque Evaldo Cruz', 30], 'Quadrilhódromo': ['Quadrilhódromo', 48],
    'Teatro Municipal Severino Cabral': ['Teatro Severino Cabral', 30],
  };
  for (const n of dados.nomes) {
    const [texto, altura] = nomes[n.nome] || [];
    if (!texto) continue;
    const pos = n.nome === 'Parque do Povo' ? [n.x, n.z + 70] : [n.x, n.z];  // o nome do parque fica no meio do pátio
    cena3d.add(rotulo(texto, pos[0], pos[1], texto !== 'Teatro Severino Cabral', altura));
  }
  const terminal = (dados.lugares || []).find(l => l.nome === TERMINAL);
  if (terminal) cena3d.add(rotulo('Terminal de Integração', terminal.x, terminal.z, true, 22));
  V.luzes(cena3d, r, pir);

  camera = new THREE.PerspectiveCamera(45, caixa.clientWidth / caixa.clientHeight, 2, 5000);
  const alvo = pir ? new THREE.Vector3(pir.x - 10, 0, pir.z - 10) : new THREE.Vector3();
  inicial = { alvo: alvo.clone(), camera: new THREE.Vector3(alvo.x + 150, 300, alvo.z + 280) };
  camera.position.copy(inicial.camera);
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(caixa.clientWidth, caixa.clientHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  caixa.prepend(renderer.domElement);

  controles = new OrbitControls(camera, renderer.domElement);
  controles.target.copy(alvo);
  controles.enableDamping = true;
  controles.screenSpacePanning = false;
  controles.maxPolarAngle = 1.25;
  controles.minDistance = 45;
  controles.maxDistance = 750;
  controles.panSpeed = VELOCIDADE_ARRASTE;
  controles.rotateSpeed = 0.7;
  controles.zoomSpeed = 1.2;
  controles.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE };
  controles.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
  controles.addEventListener('change', () => {
    // segura o mapa na borda da maquete: alvo E câmera param juntos (antes só o alvo parava e a câmera
    // seguia andando pra fora do mapa, deixando a maquete no fundo e os pinos soltos no vazio)
    // a maquete é redonda: o alvo fica dentro do círculo (com folga), não nos cantos vazios do quadrado
    const limite = r * 0.8, dist = Math.hypot(controles.target.x, controles.target.z);
    const k = dist > limite ? limite / dist : 1;
    const x = controles.target.x * k - controles.target.x;
    const z = controles.target.z * k - controles.target.z;
    if (x || z) {
      controles.target.x += x; controles.target.z += z;
      camera.position.x += x; camera.position.z += z;
    }
  });
  new ResizeObserver(() => {
    camera.aspect = caixa.clientWidth / caixa.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(caixa.clientWidth, caixa.clientHeight);
  }).observe(caixa);
  const relogio = new THREE.Clock();
  renderer.setAnimationLoop(() => { controles.update(); V.animar(relogio.getElapsedTime()); renderer.render(cena3d, camera); posicionarPinos(); });
}

// ---------- pinos (HTML por cima da maquete)
const camadaPinos = document.createElement('div');
camadaPinos.className = 'pp-city-pinos';
caixa.append(camadaPinos);
const v = new THREE.Vector3();

function posicionarPinos() {
  const w = caixa.clientWidth, h = caixa.clientHeight;
  for (const [id, m] of marcadores) {
    // a ponta do pino fica cravada no chão (antes ficava 6 m no ar e escorregava ao mover o mapa)
    v.set(m.x, m.y || 0, m.z).project(camera);
    const visivel = v.z < 1 && (id === 'previa' || passaFiltro(m.p)) && Math.abs(v.x) < 1.2 && Math.abs(v.y) < 1.2;
    m.el.hidden = !visivel;
    if (visivel) {
      m.sx = (v.x + 1) / 2 * w;
      m.sy = (1 - v.y) / 2 * h;
      m.el.style.transform = `translate(${m.sx}px, ${m.sy}px) translate(-50%, calc(-100% - 5px))`;  // 5px = bico
    }
  }
  if (aberto) {
    // a janelinha fica logo acima do pino, medindo onde o pino está de verdade na tela
    aberto.balao.hidden = aberto.m.el.hidden;
    if (!aberto.balao.hidden) {
      const base = camadaPinos.getBoundingClientRect(), pino = aberto.m.el.getBoundingClientRect();
      const margem = 8;
      const largura = aberto.balao.offsetWidth, altura = aberto.balao.offsetHeight;
      const centroX = pino.left + pino.width / 2 - base.left;
      const acima = pino.top - base.top - altura - margem;
      const abaixo = pino.bottom - base.top + margem;
      const x = THREE.MathUtils.clamp(centroX - largura / 2, margem, Math.max(margem, w - largura - margem));
      const y = THREE.MathUtils.clamp(acima >= margem ? acima : abaixo, margem, Math.max(margem, h - altura - margem));
      aberto.balao.style.transform = `translate(${x}px, ${y}px)`;
    }
  }
}

let aberto = null;
function fecharBalao() { aberto?.balao.remove(); aberto = null; caixa.classList.remove('com-balao'); }

// Figurinhas desenhadas dos pinos de referência (no lugar do emoji)
const ICONES = {
  tunel: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 20v-8a9 9 0 0 1 18 0v8"/><path d="M7 20v-7a5 5 0 0 1 10 0v7"/><path d="M12 15v5"/></svg>',
  onibus: '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="15" rx="3"/><path d="M4 11h16M8 3v8M16 3v8"/><path d="M7 18v2M17 18v2"/><circle cx="8" cy="14.5" r=".6" fill="currentColor"/><circle cx="16" cy="14.5" r=".6" fill="currentColor"/></svg>',
};
const SVG_ZAP = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2a8.2 8.2 0 0 1-4.2-1.1l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.3-.4.8-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.8 11.9 11.9 0 0 0 4.6 4c1.7.7 2.4.8 3.2.7a2.8 2.8 0 0 0 1.8-1.3c.2-.6.2-1.1.2-1.3l-.3-.2Z"/></svg>';
const SVG_INSTA = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="17.5" cy="6.5" r="1.3" fill="currentColor"/></svg>';

// Balão de loja: cabeçalho com logo, itens em etiquetas e contatos lado a lado.
function balaoLoja(p) {
  const div = el('div', { className: 'pp-city-popup pp-city-balao balao-loja' });
  const logo = p.logo ? el('img', { className: 'balao-loja-logo', src: p.logo, alt: '' })
                      : el('span', { className: 'balao-loja-logo', ariaHidden: 'true' }, p.emoji);
  const selo = p.verificada
    ? el('span', { className: 'balao-loja-selo' }, '✔ verificada')
    : el('span', { className: 'balao-loja-exemplo' }, 'Exemplo');
  div.append(el('header', {}, logo, el('div', {},
    el('b', {}, p.nome),
    el('small', {}, `${p.tipo_nome} · `, selo))));
  if (p.itens?.length) div.append(el('ul', { className: 'balao-loja-itens' }, ...p.itens.map(i => el('li', {}, i))));
  else if (p.onde) div.append(el('p', {}, `📍 ${p.onde}`));
  div.append(el('a', { className: 'botao mini cheio', href: p.url }, 'Ver cardápio'));
  const contatos = el('div', { className: 'balao-loja-contatos' });
  if (p.whatsapp) { const a = el('a', { className: 'zap', href: p.whatsapp, target: '_blank', rel: 'noopener noreferrer' }); a.innerHTML = SVG_ZAP; a.append('WhatsApp'); contatos.append(a); }
  if (p.instagram) { const a = el('a', { className: 'insta', href: p.instagram, target: '_blank', rel: 'noopener noreferrer' }); a.innerHTML = SVG_INSTA; a.append('Instagram'); contatos.append(a); }
  if (contatos.children.length) div.append(contatos);
  return div;
}

function balao(m) {
  fecharBalao();
  const p = m.p;
  if (p.verificada || p.exemplo) {
    const div = balaoLoja(p);
    const fechar = el('button', { type: 'button', className: 'balao-ponto-fechar', ariaLabel: 'Fechar' }, '✕');
    fechar.addEventListener('click', () => { fecharBalao(); m.el.focus({ preventScroll: true }); });
    div.querySelector('header').append(fechar);
    camadaPinos.append(div);
    aberto = { m, el: m.el, balao: div };
    caixa.classList.add('com-balao');
    return;
  }
  const div = document.createElement('div');
  div.className = 'pp-city-popup pp-city-balao balao-ponto';
  const figura = el('span', { className: 'balao-ponto-figura' });
  if (p.icone) figura.innerHTML = ICONES[p.icone]; else figura.textContent = p.emoji;
  const tipo = el('small', {}, p.tipo_nome + (p.da_galera ? ' · marcado pela galera' : ''));
  const fechar = el('button', { type: 'button', className: 'balao-ponto-fechar', ariaLabel: 'Fechar' }, '✕');
  fechar.addEventListener('click', fecharBalao);
  div.append(el('header', {}, figura, el('div', {}, el('b', {}, p.nome), tipo), fechar));
  if (p.tipo === 'palco') {
    const prog = Object.assign(document.createElement('button'), { type: 'button', className: 'botao mini', textContent: 'Ver a programação' });
    prog.addEventListener('click', () => { fecharBalao(); abrirPainel('palco', p.nome); });
    div.append(prog);
  }
  if (p.descricao) { const d = document.createElement('p'); d.textContent = p.descricao; div.append(d); }
  if (p.fixo) {
    // referência fixa do PP (túnel, terminal): sem fonte e sem apagar
  } else if (p.lugar) {
    div.append(Object.assign(document.createElement('small'), { className: 'pp-city-fonte', textContent: 'Lugar do OpenStreetMap' }));
  } else if (admin || p.meu) {
    const apagar = document.createElement('button');
    apagar.type = 'button';
    apagar.className = 'botao fantasma mini';
    apagar.textContent = p.meu ? 'Apagar meu ponto' : 'Apagar ponto';
    apagar.addEventListener('click', async () => {
      if (!confirm(`Apagar "${p.nome}" do mapa?`)) return;
      const r = await fetch(`${area.dataset.base}/${p.id}/apagar`, { method: 'POST', headers: { 'X-CSRF': area.dataset.csrf } });
      if (r.ok) {
        m.el.remove();
        if (m.objeto) { cena3d.remove(m.objeto); clicaveis.splice(clicaveis.indexOf(m.objeto), 1); }
        marcadores.delete(p.id); fecharBalao(); montarLegenda();
      }
    });
    div.append(apagar);
  } else if (logado && p.da_galera) {
    const denuncia = document.createElement('details');
    denuncia.className = 'denunciar-msg';
    denuncia.innerHTML = '<summary>Denunciar</summary>';
    const sel = document.createElement('select');
    sel.setAttribute('aria-label', 'Motivo da denúncia');
    for (const [v, rotulo] of Object.entries(motivos)) sel.append(new Option(rotulo, v));
    const enviar = Object.assign(document.createElement('button'), { type: 'button', className: 'botao mini fantasma', textContent: 'Enviar' });
    enviar.addEventListener('click', async () => {
      const r = await fetch(`${area.dataset.base}/${p.id}/denunciar`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': area.dataset.csrf }, body: JSON.stringify({ motivo: sel.value }),
      });
      if (!r.ok) return;
      const { escondida } = await r.json();
      denuncia.replaceWith(Object.assign(document.createElement('small'), { textContent: escondida ? 'Valeu! O ponto saiu do ar até a moderação conferir.' : 'Valeu! A moderação vai conferir.' }));
      if (escondida) { m.el.remove(); marcadores.delete(p.id); montarLegenda(); }
    });
    denuncia.append(sel, enviar);
    div.append(denuncia);
  }
  camadaPinos.append(div);
  aberto = { m, el: m.el, balao: div };
  caixa.classList.add('com-balao');  // o balão não briga com o cartão Hoje no PP
}

function adicionar(p) {
  if (!conv) return;
  const [x, z] = conv.paraCena(p.lat, p.lon);
  const el = document.createElement('button');
  el.type = 'button';
  el.className = `pp-city-pino tipo-${p.tipo}${p.lugar ? " lugar" : ""}${p.verificada ? " verificada" : ""}${p.icone ? " com-icone" : ""}`;
  el.setAttribute('aria-label', `${p.tipo_nome}: ${p.nome}`);
  const emoji = document.createElement('span');
  if (p.icone) emoji.innerHTML = ICONES[p.icone];
  else if ((p.destaque || p.exemplo) && p.logo) { emoji.append(Object.assign(document.createElement('img'), { src: p.logo, alt: '' })); el.classList.add('destaque'); }
  else emoji.textContent = p.emoji;
  emoji.setAttribute('aria-hidden', 'true');
  el.append(emoji);
  const m = { p, x, z, el, y: noPatio([x, z]) ? PATIO_Y : 0 };
  if (p.tipo === 'palco' && cena3d) {
    m.objeto = V.palco(x, z);
    m.objeto.position.y = m.y;
    m.objeto.userData = { painel: 'palco', nome: p.nome };
    clicaveis.push(m.objeto);
    cena3d.add(m.objeto);
  }
  el.addEventListener('click', (ev) => { ev.stopPropagation(); aberto?.el === el ? fecharBalao() : balao(m); });
  camadaPinos.append(el);
  marcadores.set(p.id, m);
}

async function iniciar() {
  try {
    const [cena, pontos] = await Promise.all([
      fetch(area.dataset.cena).then(r => r.json()),
      fetch(area.dataset.pontos).then(r => r.json()),
    ]);
    montar(cena);
    pontos.pontos.forEach(adicionar);
    if (area.dataset.pontoExemplo) adicionar(JSON.parse(area.dataset.pontoExemplo));
    (cena.lugares || []).forEach((l, i) => {
      // a maquete é redonda (raio da cena): lugar fora dela ficaria flutuando no vazio
      if (Math.hypot(l.x, l.z) > cena.raio - 15) return;
      const [lat, lon] = [cena.centro.lat - l.z / cena.kz, cena.centro.lon + l.x / cena.kx];
      if (l.nome === TERMINAL) {  // o terminal de ônibus é referência pra quem chega: pino de transporte, sempre à vista
        adicionar({ id: 'terminal', nome: l.nome, tipo: 'transporte', emoji: '🚌', icone: 'onibus', tipo_nome: 'Terminal de ônibus',
                    descricao: 'Onde chegam e saem os ônibus da cidade.', lat, lon, lugar: true, fixo: true });
        return;
      }
      // As plataformas internas já estão representadas pelo pino do Terminal.
      if (l.classe === 'bus' && /^(?:TIC - Plataforma |\d+$)/i.test(l.nome)) return;
      const tipo = ['bus', 'bus_stop', 'taxi'].includes(l.classe) ? 'transporte'
        : l.classe === 'pharmacy' ? 'farmacia' : l.cat;
      const cat = LUGARES[tipo];
      adicionar({ id: `lugar-${i}`, nome: l.nome, tipo, emoji: cat[0], tipo_nome: cat[1], descricao: '',
                  lat, lon, lugar: true });
    });
    if (cena.tunel) {
      const [lat, lon] = [cena.centro.lat - cena.tunel.z / cena.kz, cena.centro.lon + cena.tunel.x / cena.kx];
      adicionar({ id: 'tunel', nome: 'Túnel de acesso', tipo: 'tunel', emoji: '🚇', icone: 'tunel', tipo_nome: 'Passagem subterrânea',
                  descricao: 'Liga o Parque do Povo ao Parque Evaldo Cruz por baixo da avenida.', lat, lon, lugar: true, fixo: true });
    }
    montarLegenda();
    focarPedido();
  } catch (e) {
    aviso.hidden = false;
    console.error(e);
  }
}
iniciar();

// Um grupo por vez deixa mais fácil encontrar o que se procura na maquete.
const filtros = area.querySelector('.pp-city-filtros');
const botoesFiltro = [...filtros.querySelectorAll('.pp-city-filtro')];
const filtroStatus = filtros.querySelector('.pp-city-filtro-status');
function passaFiltro(ponto) {
  return !tiposSelecionados.length || tiposSelecionados.includes(ponto.tipo);
}
function montarLegenda() {
  filtros.hidden = false;
  const semResultados = tiposSelecionados.length > 0 && ![...marcadores]
    .some(([id, m]) => id !== 'previa' && passaFiltro(m.p));
  filtroStatus.textContent = semResultados ? 'Ainda não há pontos nessa categoria.' : '';
  filtroStatus.hidden = !semResultados;
}
function selecionarFiltro(botao) {
  tiposSelecionados = botao.dataset.tipos.split(' ').filter(Boolean);
  for (const b of botoesFiltro) b.setAttribute('aria-pressed', String(b === botao));
  if (aberto && !passaFiltro(aberto.m.p)) fecharBalao();
  montarLegenda();
}
for (const botao of botoesFiltro) {
  botao.addEventListener('click', () => selecionarFiltro(botao));
}

// ---------- marcar ponto tocando na maquete (moderação = oficial; galera = aparece na hora e pode ser denunciado)
if (logado && area.querySelector('.pp-city-marcar')) {
  const marcar = area.querySelector('.pp-city-marcar');
  const marcarNoMapa = caixa.querySelector('[data-acao=marcar]');
  const statusMarcacao = caixa.querySelector('.pp-city-marcacao-status');
  const dialogo = area.querySelector('.pp-city-ponto-dialogo');
  const form = dialogo.querySelector('.pp-city-form');
  const fechar = dialogo.querySelector('.pp-city-ponto-fechar');
  const salvar = form.querySelector('[type=submit]');
  const erro = form.querySelector('.pp-city-erro');
  const cancelar = form.querySelector('.pp-city-cancelar');
  const posicao = { behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' };
  let local = null, previa = null, inicio = null;

  const atualizarModo = (ativo) => {
    for (const botao of [marcar, marcarNoMapa]) botao.setAttribute('aria-pressed', String(ativo));
    marcar.classList.toggle('ativo', ativo);
    caixa.classList.toggle('modo-marcacao', ativo);
    statusMarcacao.hidden = !ativo;
  };
  const parar = () => {
    atualizarModo(false);
    previa?.el.remove();
    marcadores.delete('previa');
    previa = null;
    local = null;
    if (dialogo.open) dialogo.close();
    erro.hidden = true;
    form.reset();
  };
  const abrirFormulario = () => {
    if (local && !dialogo.open) dialogo.showModal();
  };
  const alternarMarcacao = (ev) => {
    if (!renderer) return;
    if (marcarNoMapa.getAttribute('aria-pressed') === 'true') return parar();
    statusMarcacao.textContent = 'Toca no mapa pra marcar o local.';
    atualizarModo(true);
    if (ev.currentTarget === marcar) caixa.scrollIntoView({ ...posicao, block: 'center' });
  };
  marcar.addEventListener('click', alternarMarcacao);
  marcarNoMapa.addEventListener('click', alternarMarcacao);

  caixa.addEventListener('pointerdown', (ev) => {
    inicio = ev.target === renderer?.domElement ? [ev.clientX, ev.clientY] : null;
  });
  caixa.addEventListener('pointerup', (ev) => {
    if (marcarNoMapa.getAttribute('aria-pressed') !== 'true' || !inicio || ev.target !== renderer?.domElement) return;
    if (Math.hypot(ev.clientX - inicio[0], ev.clientY - inicio[1]) > 6) return;  // foi arrasto, não toque
    const r = renderer.domElement.getBoundingClientRect();
    const ponteiro = new THREE.Vector2((ev.clientX - r.left) / r.width * 2 - 1, -(ev.clientY - r.top) / r.height * 2 + 1);
    const raio = new THREE.Raycaster();
    raio.setFromCamera(ponteiro, camera);
    const ponto = new THREE.Vector3();
    if (!raio.ray.intersectPlane(chaoPlano, ponto)) return;
    if (noPatio([ponto.x, ponto.z])) raio.ray.intersectPlane(patioPlano, ponto);  // pátio é mais baixo
    local = conv.paraLatLon(ponto.x, ponto.z);
    previa?.el.remove();
    const botao = Object.assign(document.createElement('button'), {
      className: 'pp-city-pino previa', type: 'button', textContent: '＋',
    });
    botao.setAttribute('aria-label', 'Editar ponto selecionado');
    botao.setAttribute('aria-haspopup', 'dialog');
    botao.addEventListener('click', abrirFormulario);
    previa = { p: { tipo: 'outro' }, x: ponto.x, z: ponto.z,
               y: noPatio([ponto.x, ponto.z]) ? PATIO_Y : 0, el: botao };
    camadaPinos.append(botao);
    marcadores.set('previa', previa);
    statusMarcacao.textContent = 'Toca no + pra editar o ponto.';
    abrirFormulario();
  });
  fechar.addEventListener('click', () => dialogo.close());
  cancelar.addEventListener('click', parar);
  dialogo.addEventListener('cancel', (ev) => {
    ev.stopPropagation();
    if (salvar.disabled) ev.preventDefault();
  });
  dialogo.addEventListener('close', () => (previa?.el || marcarNoMapa).focus({ preventScroll: true }));
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!local || salvar.disabled) return;
    const corpo = { nome: form.elements.nome.value, tipo: form.elements.tipo.value,
                    descricao: form.elements.descricao.value, ...local };
    salvar.disabled = fechar.disabled = cancelar.disabled = true;
    erro.hidden = true;
    try {
      const r = await fetch(area.dataset.criar, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': area.dataset.csrf }, body: JSON.stringify(corpo),
      });
      if (!r.ok) {
        const dados = await r.json().catch(() => ({}));
        erro.textContent = dados.erro || 'Não deu pra salvar. Confere o nome e se o ponto tá dentro da maquete.';
        erro.hidden = false;
        return;
      }
      const { ponto } = await r.json();
      adicionar(ponto);
      if (!passaFiltro(ponto)) selecionarFiltro(botoesFiltro[0]);
      else montarLegenda();
      parar();
    } catch {
      erro.textContent = 'Não deu pra salvar agora. Confere tua conexão e tenta de novo.';
      erro.hidden = false;
    } finally {
      salvar.disabled = fechar.disabled = cancelar.disabled = false;
    }
  });
}
document.addEventListener('click', (ev) => { if (aberto && !ev.target.closest('.pp-city-balao, .pp-city-pino')) fecharBalao(); });

// ---------- ir direto pra um pino (?ver=loja-3, vindo da página da barraca)
function focar(x, z, y = 0) {
  if (!controles) return;
  const dir = camera.position.clone().sub(controles.target);
  dir.setLength(Math.min(dir.length(), 140));
  // mira um pouco além do pino: ele fica na parte de baixo da tela e o balão cabe em cima
  const frente = new THREE.Vector3(-dir.x, 0, -dir.z).normalize().multiplyScalar(dir.length() * 0.22);
  const alvo = new THREE.Vector3(x, y, z).add(frente);
  voar(alvo, alvo.clone().add(dir), 700);
}
function focarPedido() {
  if (lojaMarcar) return lojaMarcar.comecar();
  const m = marcadores.get(new URLSearchParams(location.search).get('ver'));
  if (!m) return;
  focar(m.x, m.z, m.y);
  setTimeout(() => balao(m), 750);
}

// ---------- a loja marca onde fica a barraca (só a dona, vindo da Área da loja)
const lojaMarcar = area.dataset.loja ? (() => {
  const loja = JSON.parse(area.dataset.loja);
  const cartao = area.querySelector('.pp-city-loja');
  const salvar = cartao.querySelector('.pp-city-loja-salvar');
  const erro = cartao.querySelector('.pp-city-erro');
  let local = null, previa = null, inicio = null;
  const marcarEm = (x, z) => {
    previa?.el.remove();
    previa = { p: { tipo: 'barraca' }, x, z, y: 0,
               el: Object.assign(document.createElement('span'), { className: 'pp-city-pino verificada previa', textContent: '🛖' }) };
    camadaPinos.append(previa.el);
    marcadores.set('previa', previa);
  };
  caixa.addEventListener('pointerdown', (ev) => { inicio = [ev.clientX, ev.clientY]; });
  caixa.addEventListener('pointerup', (ev) => {
    if (!inicio || !conv || ev.target.closest('button, .pp-city-balao')) return;
    if (Math.hypot(ev.clientX - inicio[0], ev.clientY - inicio[1]) > 6) return;  // foi arrasto, não toque
    const r = renderer.domElement.getBoundingClientRect();
    const raio = new THREE.Raycaster();
    raio.setFromCamera(new THREE.Vector2((ev.clientX - r.left) / r.width * 2 - 1, -(ev.clientY - r.top) / r.height * 2 + 1), camera);
    const ponto = new THREE.Vector3();
    if (!raio.ray.intersectPlane(chaoPlano, ponto)) return;
    local = conv.paraLatLon(ponto.x, ponto.z);
    marcarEm(ponto.x, ponto.z);
    salvar.disabled = false;
    erro.hidden = true;
  });
  salvar.addEventListener('click', async () => {
    if (!local) return;
    salvar.disabled = true;
    const corpo = new FormData();
    corpo.append('csrf', area.dataset.lojaCsrf);
    corpo.append('lat', local.lat);
    corpo.append('lon', local.lon);
    const r = await fetch(loja.salvar, { method: 'POST', body: corpo, headers: { Accept: 'application/json' } });
    if (r.ok) { location.href = (await r.json()).voltar; return; }
    erro.textContent = 'Não deu pra salvar. Marca dentro da maquete, perto do Parque do Povo.';
    erro.hidden = false;
    salvar.disabled = false;
  });
  return {
    comecar() {
      const atual = marcadores.get(`loja-${loja.id}`);
      if (atual) { atual.el.remove(); marcadores.delete(`loja-${loja.id}`); }  // a prévia ocupa o lugar dele
      if (loja.lat == null) return;
      const [x, z] = conv.paraCena(loja.lat, loja.lon);
      marcarEm(x, z);
      focar(x, z);
    },
  };
})() : null;

// ---------- botões e gestos pensados pro celular
const dica = caixa.querySelector('.pp-city-dica-gesto');
caixa.addEventListener('pointerdown', () => dica?.classList.add('sumir'), { once: true });

let animacao = null;
function voar(alvo, posicao, ms = 450) {
  if (!controles) return;
  const a0 = controles.target.clone(), p0 = camera.position.clone(), t0 = performance.now();
  cancelAnimationFrame(animacao);
  const passo = (t) => {
    const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    controles.target.lerpVectors(a0, alvo, e);
    camera.position.lerpVectors(p0, posicao, e);
    if (k < 1) animacao = requestAnimationFrame(passo);
  };
  animacao = requestAnimationFrame(passo);
}
function zoom(fator) {
  if (!controles) return;
  const dir = camera.position.clone().sub(controles.target);
  const dist = THREE.MathUtils.clamp(dir.length() * fator, controles.minDistance, controles.maxDistance);
  voar(controles.target.clone(), controles.target.clone().add(dir.setLength(dist)), 250);
}
function telaCheia(ligar) {
  caixa.classList.toggle('tela-cheia', ligar);
  document.body.classList.toggle('pp-city-tela-cheia', ligar);
  const b = caixa.querySelector('[data-acao=tela]');
  b.title = ligar ? 'Sair da tela cheia' : 'Tela cheia';
  b.setAttribute('aria-label', b.title);
}
caixa.querySelector('.pp-city-botoes').addEventListener('click', (ev) => {
  const botao = ev.target.closest('button');
  const acao = botao?.dataset.acao;
  if (acao === 'mais') zoom(0.7);
  else if (acao === 'menos') zoom(1.45);
  else if (acao === 'centro' && inicial) voar(inicial.alvo, inicial.camera);
  else if (acao === 'tela') telaCheia(!caixa.classList.contains('tela-cheia'));
  else if (acao === 'mao' && controles) {
    const ativo = caixa.classList.toggle('modo-mao');
    botao.setAttribute('aria-pressed', String(ativo));
    controles.panSpeed = VELOCIDADE_ARRASTE * (ativo ? 2 : 1);
    controles.mouseButtons.LEFT = ativo ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE;
  }
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && !ev.target.closest('.pp-city-ponto-dialogo') && caixa.classList.contains('tela-cheia')) telaCheia(false); });

// ---------- camada "ao vivo": cartão Hoje no PP, painel da noite e objetos que respondem ao toque
const cartaoHoje = caixa.querySelector('.pp-city-hoje');
const painel = caixa.querySelector('.pp-city-painel');
let vivo = null, painelAberto = null;

const el = (tag, props = {}, ...filhos) => { const e = Object.assign(document.createElement(tag), props); e.append(...filhos); return e; };
const sem_acento = (t) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
function falta(min) {
  if (min < 60) return `em ${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return h >= 24 ? `em ${Math.round(h / 24)} dia${h >= 48 ? 's' : ''}` : `em ${h}h${m ? String(m).padStart(2, '0') : ''}`;
}

function desenharHoje() {
  if (!vivo) return;
  const destaque = vivo.agora || vivo.proximo;
  cartaoHoje.querySelector('b').textContent = destaque?.nome || 'Programação';
  const legenda = cartaoHoje.querySelector('small');
  legenda.hidden = !destaque;
  legenda.textContent = destaque
    ? [vivo.agora ? 'Agora' : vivo.hoje ? 'Hoje' : vivo.dia, destaque.hora].filter(Boolean).join(' · ')
    : '';
  cartaoHoje.hidden = false;
  if (painelAberto) abrirPainel(painelAberto.tipo, painelAberto.nome);
}

function linhaDoTempo(shows) {
  return el('ol', { className: 'pp-city-linha' }, ...shows.map((s) => el('li', { className: `estado-${s.estado}` },
    el('span', { className: 'ponto', 'aria-hidden': true }),
    el('div', {},
      el('b', { textContent: `${s.hora} · ${s.nome}` }),
      el('small', { textContent: s.local + (s.estado === 'agora' ? ' · tá rolando' : s.estado === 'proximo' && vivo.proximo ? ` · ${falta(vivo.proximo.falta_min)}` : s.estado === 'passou' ? ' · já foi' : '') }),
    ))));
}

function abrirPainel(tipo, nome = '') {
  if (!vivo) return;
  painelAberto = { tipo, nome };
  const titulo = painel.querySelector('.pp-city-painel-titulo');
  const corpo = painel.querySelector('.pp-city-painel-corpo');
  corpo.replaceChildren();
  if (tipo === 'palco') {
    titulo.textContent = `🎤 ${nome}`;
    const chave = sem_acento(nome).replace(/^palco\s*/, '');
    const doPalco = vivo.shows.filter(s => { const l = sem_acento(s.local); return l.includes(chave) || chave.includes(l.replace(/^palco\s*(das?\s*)?/, '')); });
    if (doPalco.length) corpo.append(linhaDoTempo(doPalco));
    else corpo.append(el('p', { className: 'muted', textContent: 'Esse palco ainda não tem show na programação. Olha a noite toda:' }), linhaDoTempo(vivo.shows));
  } else {
    titulo.textContent = vivo.hoje ? `🌙 Noite de ${vivo.dia} no PP` : `📅 Próxima noite: ${vivo.dia}`;
    if (vivo.evento) {
      corpo.append(el('div', { className: 'pp-city-evento' },
        el('b', { textContent: vivo.evento.atracao }),
        el('small', { textContent: [vivo.evento.detalhes, vivo.evento.vao != null ? `${vivo.evento.vao} pessoa${vivo.evento.vao === 1 ? '' : 's'} disseram que vão` : ''].filter(Boolean).join(' · ') })));
    }
    corpo.append(linhaDoTempo(vivo.shows));
    for (const t of vivo.turmas) {
      corpo.append(el('a', { className: 'pp-city-turma', href: area.dataset.turma.replace(/0$/, t.id) },
        el('b', { textContent: `👋 ${t.nome}` }),
        el('small', { textContent: [t.quando, t.onde, `${t.confirmados}/${t.membros} confirmados`].filter(Boolean).join(' · ') })));
    }
  }
  painel.hidden = false;
  cartaoHoje.setAttribute('aria-expanded', 'true');
  caixa.querySelector('.pp-city-dica-gesto')?.classList.add('sumir');
}

function fecharPainel() {
  painel.hidden = true;
  painelAberto = null;
  cartaoHoje.setAttribute('aria-expanded', 'false');
}
painel.querySelector('.pp-city-painel-fechar').addEventListener('click', () => {
  fecharPainel();
  if (!cartaoHoje.hidden && !caixa.classList.contains('com-balao')) cartaoHoje.focus({ preventScroll: true });
});
cartaoHoje.addEventListener('click', () => painelAberto?.tipo === 'noite' ? fecharPainel() : abrirPainel('noite'));

async function atualizarVivo() {
  if (document.hidden) return;
  try { vivo = await (await fetch(area.dataset.agora)).json(); desenharHoje(); } catch { /* tenta de novo no próximo minuto */ }
}
atualizarVivo();
setInterval(atualizarVivo, 60000);
document.addEventListener('visibilitychange', atualizarVivo);

// tocar num objeto 3D (Pirâmide, palco) abre o painel dele
let toque = null;
caixa.addEventListener('pointerdown', (ev) => { toque = [ev.clientX, ev.clientY]; });
caixa.addEventListener('pointerup', (ev) => {
  if (!toque || !renderer || ev.target !== renderer.domElement) return;
  if (Math.hypot(ev.clientX - toque[0], ev.clientY - toque[1]) > 6) return;
  if (area.querySelector('.pp-city-marcar')?.getAttribute('aria-pressed') === 'true') return;
  const r = renderer.domElement.getBoundingClientRect();
  const raio = new THREE.Raycaster();
  raio.setFromCamera(new THREE.Vector2((ev.clientX - r.left) / r.width * 2 - 1, -(ev.clientY - r.top) / r.height * 2 + 1), camera);
  for (const hit of raio.intersectObjects(clicaveis, true)) {
    let o = hit.object;
    while (o && !o.userData.painel) o = o.parent;
    if (o) { abrirPainel(o.userData.painel, o.userData.nome); return; }
  }
});

// ---------- nome da rua ao passar o mouse (no celular, ao tocar na rua)
const dicaRua = Object.assign(document.createElement('div'), { className: 'pp-city-nome-rua', hidden: true });
caixa.append(dicaRua);
let nomesRuas = [];
fetch(area.dataset.cena).then(r => r.json()).then(c => { nomesRuas = c.nomes_ruas || []; }).catch(() => {});
function ruaPerto(x, z) {
  let melhor = null, dist = 9;
  for (const r of nomesRuas) for (const linha of r.p) for (let i = 1; i < linha.length; i++) {
    const [ax, az] = linha[i - 1], [bx, bz] = linha[i], dx = bx - ax, dz = bz - az;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz || 1)));
    const d = Math.hypot(ax + dx * t - x, az + dz * t - z);
    if (d < dist) { dist = d; melhor = r.n; }
  }
  return melhor;
}
function mostrarNomeRua(ev) {
  if (!renderer || !camera || ev.target !== renderer.domElement) { dicaRua.hidden = true; return; }
  const r = renderer.domElement.getBoundingClientRect();
  const raio = new THREE.Raycaster();
  raio.setFromCamera(new THREE.Vector2((ev.clientX - r.left) / r.width * 2 - 1, -(ev.clientY - r.top) / r.height * 2 + 1), camera);
  const ponto = new THREE.Vector3();
  if (!raio.ray.intersectPlane(chaoPlano, ponto) || noPatio([ponto.x, ponto.z])) { dicaRua.hidden = true; return; }
  const nome = ruaPerto(ponto.x, ponto.z);
  if (!nome) { dicaRua.hidden = true; return; }
  dicaRua.textContent = nome;
  dicaRua.style.transform = `translate(${ev.clientX - r.left + 14}px, ${ev.clientY - r.top - 34}px)`;
  dicaRua.hidden = false;
}
let esperaMouse = 0;
caixa.addEventListener('pointermove', (ev) => {
  if (ev.pointerType !== 'mouse' || ev.buttons) { dicaRua.hidden = true; return; }
  cancelAnimationFrame(esperaMouse);
  esperaMouse = requestAnimationFrame(() => mostrarNomeRua(ev));
});
caixa.addEventListener('pointerleave', () => { dicaRua.hidden = true; });
let toqueRua = null;
caixa.addEventListener('pointerdown', (ev) => { if (ev.pointerType !== 'mouse') toqueRua = [ev.clientX, ev.clientY]; });
caixa.addEventListener('pointerup', (ev) => {
  if (ev.pointerType === 'mouse' || !toqueRua || Math.hypot(ev.clientX - toqueRua[0], ev.clientY - toqueRua[1]) > 6) return;
  mostrarNomeRua(ev);
  clearTimeout(toqueRua.t);
  setTimeout(() => { dicaRua.hidden = true; }, 2500);
});
