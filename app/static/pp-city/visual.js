// Enfeites da maquete do PP City: noite de São João, janelas acesas, piso, bandeirinhas, balões e palcos.
// Tudo procedural (sem imagens baixadas) e leve pra celular.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/BufferGeometryUtils.js';

export const MOVIMENTO = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const animacoes = [];
export function animar(t) { for (const f of animacoes) f(t); }
const quandoMexe = (f) => { if (MOVIMENTO) animacoes.push(f); };

const JUNINAS = [0xffc73a, 0xe63970, 0x1fa67a, 0x3b82f6, 0xff6b1a, 0xffffff];
let semente = 11;
const sorte = () => (semente = (semente * 16807) % 2147483647) / 2147483647;

function canvas(w, h, desenhar) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  desenhar(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

// ---------- céu noturno com estrelas
export function ceu(cena) {
  const geo = new THREE.SphereGeometry(2200, 32, 16);
  const cores = [], pos = geo.attributes.position, topo = new THREE.Color(0x0d0822), horizonte = new THREE.Color(0x4a2f6e);
  for (let i = 0; i < pos.count; i++) {
    const k = THREE.MathUtils.clamp(pos.getY(i) / 2200, 0, 1);
    const c = horizonte.clone().lerp(topo, Math.pow(k, 0.55));
    cores.push(c.r, c.g, c.b);
  }
  geo.setAttribute('color', new THREE.Float32BufferAttribute(cores, 3));
  cena.add(new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide, fog: false, depthWrite: false })));
  const estrelas = [];
  for (let i = 0; i < 700; i++) {
    const a = sorte() * Math.PI * 2, e = 0.12 + sorte() * 1.3;
    estrelas.push(Math.cos(a) * Math.cos(e) * 2000, Math.sin(e) * 2000, Math.sin(a) * Math.cos(e) * 2000);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(estrelas, 3));
  const mat = new THREE.PointsMaterial({ color: 0xfff6dc, size: 1.8, sizeAttenuation: false, fog: false, transparent: true, opacity: 0.9 });
  cena.add(new THREE.Points(g, mat));
  quandoMexe((t) => { mat.opacity = 0.75 + Math.sin(t * 1.3) * 0.15; });
  cena.fog = new THREE.Fog(0x2a1d4a, 650, 1600);
}

// ---------- luzes da noite
export function luzes(cena, r, pir) {
  cena.add(new THREE.HemisphereLight(0xb9b0ff, 0x3b2a55, 1.25));
  cena.add(new THREE.AmbientLight(0xffe2c0, 0.35));
  const lua = new THREE.DirectionalLight(0xd4dcff, 1.3);
  lua.position.set(-260, 420, 160);
  lua.castShadow = true;
  lua.shadow.mapSize.set(2048, 2048);
  lua.shadow.bias = -0.0005;
  Object.assign(lua.shadow.camera, { left: -r, right: r, top: r, bottom: -r, near: 10, far: 1400 });
  cena.add(lua);
  if (pir) {
    const quente = new THREE.PointLight(0xffa94d, 600, 220, 1.4);
    quente.position.set(pir.x, 9, pir.z);  // luz saindo de baixo do telhado, como o salão aceso
    cena.add(quente);
    quandoMexe((t) => { quente.intensity = 560 + Math.sin(t * 3.1) * 50 + Math.sin(t * 7.3) * 25; });
  }
}

// ---------- prédios e casas com janelas acesas e telhado de outra cor
function texturasJanela(colunas, linhas, chanceAcesa) {
  const W = 256, H = 256, cw = W / colunas, ch = H / linhas;
  const acesas = [];
  for (let i = 0; i < colunas * linhas; i++) acesas.push(sorte() < chanceAcesa);
  const desenhar = (luz) => (ctx) => {
    ctx.fillStyle = luz ? '#000' : '#fff';
    ctx.fillRect(0, 0, W, H);
    for (let y = 0; y < linhas; y++) for (let x = 0; x < colunas; x++) {
      const acesa = acesas[y * colunas + x];
      if (luz && !acesa) continue;
      ctx.fillStyle = luz ? (sorte() < 0.25 ? '#ffe9b0' : '#ffc76a') : (acesa ? '#fff1c9' : '#4a4466');
      ctx.fillRect(x * cw + cw * 0.28, y * ch + ch * 0.25, cw * 0.44, ch * 0.45);
    }
  };
  return { mapa: canvas(W, H, desenhar(false)), luz: canvas(W, H, desenhar(true)) };
}

// telhado de bairro: muitos telhadinhos de casas, em tons de barro, cinza e branco
function texturaTelhados() {
  const tons = ['#b8664a', '#a65a42', '#c98a62', '#8f8a99', '#d8cfc2', '#9b5a46', '#b7a089'];
  const t = canvas(512, 512, (ctx, w, h) => {
    ctx.fillStyle = '#6e5f57'; ctx.fillRect(0, 0, w, h);
    for (let y = 0; y < h; y += 36 + Math.floor(sorte() * 8)) {
      for (let x = 0; x < w;) {
        const lw = 26 + Math.floor(sorte() * 40), lh = 30 + Math.floor(sorte() * 10);
        ctx.fillStyle = tons[Math.floor(sorte() * tons.length)];
        ctx.fillRect(x + 1.5, y + 1.5, lw - 3, lh - 3);
        ctx.fillStyle = 'rgba(0,0,0,.14)';  // cumeeira
        ctx.fillRect(x + 1.5, y + lh / 2 - 1, lw - 3, 2);
        x += lw;
      }
    }
  });
  t.repeat.set(1 / 60, 1 / 60);
  return t;
}

// Construções no estilo maquete: cores lisas com leve variação, quina marcada por um contorno fino
// e, só nos prédios altos, uma grade limpa de janelas com algumas acesas.
export function construcoes(itens, { cores, telhados, colunas = 0, linhas = 0, chance = 0, metrosX = 1, metrosY = 1,
                                     forma, janelas = false, platibanda = false }) {
  const tex = janelas ? texturasJanela(colunas, linhas, chance) : null;
  if (tex) for (const t of [tex.mapa, tex.luz]) t.repeat.set(1 / metrosX, 1 / metrosY);
  const paredes = new Map(), tetos = new Map();
  const parede = (cor) => paredes.get(cor) || paredes.set(cor, new THREE.MeshLambertMaterial(tex
    ? { color: cor, map: tex.mapa, emissive: 0xffc76a, emissiveMap: tex.luz, emissiveIntensity: 0.8 }
    : { color: cor })).get(cor);
  const teto = (cor) => tetos.get(cor) || tetos.set(cor, new THREE.MeshLambertMaterial({ color: cor })).get(cor);
  const quinas = [];
  const grupo = new THREE.Group();
  if (!janelas) {
    // casario: tudo numa geometria só, com a cor de cada casa nos vértices (leve no celular)
    const geos = [];
    const cTeto = new THREE.Color(), cParede = new THREE.Color();
    for (const item of itens) {
      const [anel, ...buracos] = item.a;
      const g = new THREE.ExtrudeGeometry(forma(anel, buracos), { depth: item.h, bevelEnabled: false });
      g.rotateX(-Math.PI / 2);
      g.deleteAttribute('uv');
      const k = Math.abs(Math.round(anel[0][0] * 13 + anel[0][1] * 7));
      cTeto.set(telhados[k % telhados.length]);
      cParede.set(cores[k % cores.length]);
      const n = g.attributes.normal, cor = new Float32Array(n.count * 3);
      for (let v = 0; v < n.count; v++) {
        const c = n.getY(v) > 0.5 ? cTeto : cParede;
        cor[v * 3] = c.r; cor[v * 3 + 1] = c.g; cor[v * 3 + 2] = c.b;
      }
      g.setAttribute('color', new THREE.BufferAttribute(cor, 3));
      geos.push(g.index ? g.toNonIndexed() : g);
      quinas.push(new THREE.EdgesGeometry(g, 30));
    }
    if (geos.length) {
      const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshLambertMaterial({ vertexColors: true }));
      m.castShadow = true;
      m.receiveShadow = true;
      grupo.add(m);
      grupo.add(new THREE.LineSegments(mergeGeometries(quinas),
        new THREE.LineBasicMaterial({ color: 0x3a2f4a, transparent: true, opacity: 0.3 })));
    }
    return grupo;
  }
  itens.forEach((item, i) => {
    const [anel, ...buracos] = item.a;
    const g = new THREE.ExtrudeGeometry(forma(anel, buracos), { depth: item.h, bevelEnabled: false });
    g.rotateX(-Math.PI / 2);
    const k = Math.abs(Math.round(anel[0][0] * 13 + anel[0][1] * 7));  // variação fixa por construção
    const m = new THREE.Mesh(g, [teto(telhados[k % telhados.length]), parede(cores[k % cores.length])]);
    m.castShadow = true;
    m.receiveShadow = true;
    grupo.add(m);
    quinas.push(new THREE.EdgesGeometry(g, 30));
    if (platibanda) {  // mureta em volta do teto, como nas casas e lojas de Campina
      const borda = new THREE.ExtrudeGeometry(forma(anel, buracos), { depth: 0.6, bevelEnabled: false });
      borda.rotateX(-Math.PI / 2);
      borda.translate(0, item.h, 0);
      borda.scale(1, 1, 1);
      const mureta = new THREE.Mesh(borda, parede(cores[k % cores.length]));
      mureta.scale.set(1, 1, 1);
      grupo.add(mureta);
    }
  });
  if (quinas.length) {
    grupo.add(new THREE.LineSegments(mergeGeometries(quinas),
      new THREE.LineBasicMaterial({ color: 0x3a2f4a, transparent: true, opacity: 0.35 })));
  }
  return grupo;
}

// ---------- piso de pedra do pátio
export function pisoPatio(poligonos, forma, y) {
  if (!poligonos.length) return null;
  const tex = canvas(256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#cfc8bd'; ctx.fillRect(0, 0, w, h);
    for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) {
      const tom = 196 + Math.floor(sorte() * 22);
      ctx.fillStyle = `rgb(${tom},${tom - 6},${tom - 14})`;
      ctx.fillRect(i * 32 + 1.5, j * 32 + 1.5, 29, 29);
    }
  });
  tex.repeat.set(1 / 10, 1 / 10);
  const geos = poligonos.map(([anel, ...buracos]) => {
    const g = new THREE.ShapeGeometry(forma(anel, buracos));
    g.rotateX(-Math.PI / 2);
    g.translate(0, y, 0);
    return g;
  });
  const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshLambertMaterial({ map: tex, color: 0xffffff, emissive: 0x2a2030 }));
  m.receiveShadow = true;
  return m;
}

// ---------- ruas: calçada, asfalto e faixa central tracejada
function fita(p, largura, y, saida, juntas = true) {
  const meia = largura / 2;
  for (let i = 0; i < p.length - 1; i++) {
    const [x1, z1] = p[i], [x2, z2] = p[i + 1];
    const dx = x2 - x1, dz = z2 - z1, len = Math.hypot(dx, dz) || 1;
    const nx = -dz / len * meia, nz = dx / len * meia;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute([
      x1 + nx, y, z1 + nz, x2 + nx, y, z2 + nz, x2 - nx, y, z2 - nz,
      x1 + nx, y, z1 + nz, x2 - nx, y, z2 - nz, x1 - nx, y, z1 - nz,
    ], 3));
    g.computeVertexNormals();
    saida.push(g);
    if (juntas) {
      const j = new THREE.CircleGeometry(meia, 10).toNonIndexed();
      j.deleteAttribute('uv');
      j.rotateX(-Math.PI / 2);
      j.translate(x2, y, z2);
      saida.push(j);
    }
  }
}

export function ruas(lista) {
  const calcada = [], asfalto = [], caminho = [], faixa = [];
  for (const r of lista) {
    if (r.c === 'path' || r.c === 'track') { fita(r.p, r.l, 0.14, caminho); continue; }
    fita(r.p, r.l + 3.2, 0.1, calcada);
    fita(r.p, r.l, 0.12, asfalto);
    if (r.l >= 8) {
      for (let i = 0; i < r.p.length - 1; i++) {
        const [x1, z1] = r.p[i], [x2, z2] = r.p[i + 1];
        const len = Math.hypot(x2 - x1, z2 - z1);
        for (let d = 2; d + 3 < len; d += 7) {
          const a = d / len, b = (d + 3) / len;
          fita([[x1 + (x2 - x1) * a, z1 + (z2 - z1) * a], [x1 + (x2 - x1) * b, z1 + (z2 - z1) * b]], 0.35, 0.15, faixa, false);
        }
      }
    }
  }
  const grupo = new THREE.Group();
  const add = (geos, cor, extra = {}) => {
    if (!geos.length) return;
    const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshLambertMaterial({ color: cor, side: THREE.DoubleSide, ...extra }));
    m.receiveShadow = true;
    grupo.add(m);
  };
  add(calcada, 0xb3a89a);
  add(asfalto, 0x3a3452);
  add(caminho, 0xd8c49c);
  add(faixa, 0xffd27a, { emissive: 0x6b4a10 });
  return grupo;
}

// ---------- árvores com tons diferentes
export function arvores(pontos) {
  const tronco = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.5, 0.7, 4, 6), new THREE.MeshLambertMaterial({ color: 0x6b4026 }), pontos.length);
  const copa = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(3.6, 0), new THREE.MeshLambertMaterial({ color: 0xffffff, flatShading: true }), pontos.length);
  const tons = [0x2f8f55, 0x3fa865, 0x2a7a4a, 0x4cb06a].map(c => new THREE.Color(c));
  const m = new THREE.Matrix4(), q = new THREE.Quaternion();
  pontos.forEach(([x, z], i) => {
    const s = 0.8 + ((i * 37) % 10) / 20;
    tronco.setMatrixAt(i, m.compose(new THREE.Vector3(x, 2 * s, z), q, new THREE.Vector3(s, s, s)));
    copa.setMatrixAt(i, m.compose(new THREE.Vector3(x, 5.5 * s, z), q.setFromEuler(new THREE.Euler(0, i, 0)), new THREE.Vector3(s, s * 1.1, s)));
    copa.setColorAt(i, tons[i % tons.length]);
  });
  copa.castShadow = true;
  const g = new THREE.Group();
  g.add(tronco, copa);
  return g;
}

// ---------- água com brilho
export function agua(poligonos, forma, y) {
  if (!poligonos.length) return null;
  const geos = poligonos.map(([anel, ...buracos]) => {
    const g = new THREE.ShapeGeometry(forma(anel, buracos));
    g.rotateX(-Math.PI / 2);
    g.translate(0, y, 0);
    return g;
  });
  const mat = new THREE.MeshPhongMaterial({ color: 0x2f74e0, shininess: 120, specular: 0xbfd4ff, emissive: 0x0d2f7a, emissiveIntensity: 0.8 });
  quandoMexe((t) => { mat.emissiveIntensity = 0.7 + Math.sin(t * 1.7) * 0.2; });
  return new THREE.Mesh(mergeGeometries(geos), mat);
}

// ---------- bandeirinhas cruzando o pátio, com balanço no vento
function dentro([x, z], anel) {
  let d = false;
  for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) {
    const [xi, zi] = anel[i], [xj, zj] = anel[j];
    if ((zi > z) !== (zj > z) && x < (xj - xi) * (z - zi) / (zj - zi) + xi) d = !d;
  }
  return d;
}

const tempo = { value: 0 };
quandoMexe((t) => { tempo.value = t; });

export function bandeirinhas(patios, evitar = []) {
  const grupo = new THREE.Group();
  if (!patios.length) return grupo;
  const anel = patios[0][0];
  const xs = anel.map(p => p[0]), zs = anel.map(p => p[1]);
  const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
  const longe = (p) => evitar.every(([ex, ez, raio]) => Math.hypot(p[0] - ex, p[1] - ez) > raio);
  // postes numa grade dentro do pátio
  const postes = [];
  for (let x = x0 + 18; x < x1; x += 34) for (let z = z0 + 18; z < z1; z += 34) {
    const p = [x, z];
    if (dentro(p, anel) && longe(p)) postes.push(p);
  }
  const cordoes = [];
  for (const a of postes) for (const b of postes) {
    const d = Math.hypot(a[0] - b[0], a[1] - b[1]);
    if (a !== b && a[0] <= b[0] && d > 20 && d < 50 && cordoes.length < 70) cordoes.push([a, b]);
  }
  const ALT = 10, flags = [];
  const linhas = [];
  for (const [a, b] of cordoes) {
    const d = Math.hypot(a[0] - b[0], a[1] - b[1]), n = Math.floor(d / 1.6);
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      const p = new THREE.Vector3(a[0] + (b[0] - a[0]) * t, ALT - Math.sin(t * Math.PI) * 1.8, a[1] + (b[1] - a[1]) * t);
      linhas.push(p);
      if (i < n) { linhas.push(p.clone()); }
      if (i > 0 && i < n) flags.push({ p, ang: Math.atan2(b[1] - a[1], b[0] - a[0]) });
    }
    linhas.pop();
  }
  const fio = new THREE.BufferGeometry().setFromPoints(linhas);
  grupo.add(new THREE.LineSegments(fio, new THREE.LineBasicMaterial({ color: 0x2a2140 })));
  const poste = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.25, 0.3, ALT + 1, 6), new THREE.MeshLambertMaterial({ color: 0x6b5a4a }), postes.length);
  const m = new THREE.Matrix4();
  postes.forEach(([x, z], i) => poste.setMatrixAt(i, m.makeTranslation(x, (ALT + 1) / 2, z)));
  grupo.add(poste);
  // bandeirinha: triângulo pendurado (topo em y=0, ponta em y=-1.4)
  const tri = new THREE.BufferGeometry();
  tri.setAttribute('position', new THREE.Float32BufferAttribute([-0.6, 0, 0, 0.6, 0, 0, 0, -1.4, 0], 3));
  tri.computeVertexNormals();
  const mat = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide });
  if (MOVIMENTO) {
    mat.onBeforeCompile = (shader) => {
      shader.uniforms.uTempo = tempo;
      shader.vertexShader = 'uniform float uTempo;\n' + shader.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
        float fase = instanceMatrix[3].x * 0.35 + instanceMatrix[3].z * 0.35;
        transformed.z += sin(uTempo * 2.4 + fase) * 0.35 * (-position.y);`);
    };
  }
  const bandeiras = new THREE.InstancedMesh(tri, mat, flags.length);
  const q = new THREE.Quaternion(), um = new THREE.Vector3(1, 1, 1);
  flags.forEach(({ p, ang }, i) => {
    bandeiras.setMatrixAt(i, m.compose(p, q.setFromEuler(new THREE.Euler(0, -ang, 0)), um));
    bandeiras.setColorAt(i, new THREE.Color(JUNINAS[i % JUNINAS.length]));
  });
  grupo.add(bandeiras);
  return grupo;
}

// ---------- balões juninos flutuando e brilhando
function brilho(cor) {
  const tex = canvas(64, 64, (ctx) => {
    const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.35, 'rgba(255,255,255,.55)'); g.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, 64, 64);
  });
  return new THREE.SpriteMaterial({ map: tex, color: cor, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false });
}

export function baloes(patios, quantos = 14) {
  const grupo = new THREE.Group();
  if (!patios.length) return grupo;
  const anel = patios[0][0];
  const xs = anel.map(p => p[0]), zs = anel.map(p => p[1]);
  const corpo = new THREE.CylinderGeometry(1.6, 1.0, 3.4, 8);
  for (let i = 0, tent = 0; i < quantos && tent < 400; tent++) {
    const p = [Math.min(...xs) + sorte() * (Math.max(...xs) - Math.min(...xs)), Math.min(...zs) + sorte() * (Math.max(...zs) - Math.min(...zs))];
    if (!dentro(p, anel)) continue;
    const cor = [0xff6b1a, 0xffc73a, 0xe63970][i % 3];
    const b = new THREE.Group();
    b.add(new THREE.Mesh(corpo, new THREE.MeshLambertMaterial({ color: cor, emissive: cor, emissiveIntensity: 0.9 })));
    const s = new THREE.Sprite(brilho(cor));
    s.scale.set(12, 12, 1);
    b.add(s);
    const base = 24 + sorte() * 26;
    b.position.set(p[0], base, p[1]);
    const fase = sorte() * 10;
    quandoMexe((t) => { b.position.y = base + Math.sin(t * 0.6 + fase) * 1.6; b.rotation.y = t * 0.2 + fase; });
    grupo.add(b);
    i++;
  }
  return grupo;
}

// ---------- palco 3D (onde a moderação marcou um palco)
export function palco(x, z) {
  const g = new THREE.Group();
  const escuro = new THREE.MeshLambertMaterial({ color: 0x2a2438 });
  const deck = new THREE.Mesh(new THREE.BoxGeometry(26, 2.4, 14), escuro);
  deck.position.y = 1.2;
  deck.castShadow = true;
  const ferro = new THREE.MeshLambertMaterial({ color: 0x8c8aa0 });
  const pilar = new THREE.BoxGeometry(0.8, 14, 0.8);
  for (const dx of [-12.5, 12.5]) for (const dz of [-6.5, 6.5]) {
    const p = new THREE.Mesh(pilar, ferro);
    p.position.set(dx, 9.2, dz);
    g.add(p);
  }
  const teto = new THREE.Mesh(new THREE.BoxGeometry(27, 1, 15), ferro);
  teto.position.y = 16.4;
  teto.castShadow = true;
  // telão com degradê junino
  const telaTex = canvas(256, 128, (ctx, w, h) => {
    const gr = ctx.createLinearGradient(0, 0, w, h);
    gr.addColorStop(0, '#ff6b1a'); gr.addColorStop(0.5, '#e63970'); gr.addColorStop(1, '#ffc73a');
    ctx.fillStyle = gr; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(255,255,255,.9)'; ctx.font = '800 44px sans-serif'; ctx.textAlign = 'center';
    ctx.fillText('PP 2027', w / 2, h / 2 + 15);
  });
  const tela = new THREE.Mesh(new THREE.PlaneGeometry(18, 9), new THREE.MeshBasicMaterial({ map: telaTex }));
  tela.position.set(0, 9.5, -6.3);
  const fundo = new THREE.Mesh(new THREE.BoxGeometry(20, 10.5, 0.6), escuro);
  fundo.position.set(0, 9.5, -6.7);
  g.add(deck, teto, fundo, tela);
  // canhões de luz coloridos
  const cones = [];
  [0xff3d7f, 0x3b82f6, 0xffc73a, 0x1fa67a].forEach((cor, i) => {
    const c = new THREE.Mesh(new THREE.ConeGeometry(4.5, 14, 16, 1, true),
      new THREE.MeshBasicMaterial({ color: cor, transparent: true, opacity: 0.22, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
    c.position.set(-9 + i * 6, 9.2, 2);
    g.add(c);
    cones.push(c);
  });
  const luz = new THREE.PointLight(0xff3d7f, 500, 90, 1.5);
  luz.position.set(0, 12, 8);
  g.add(luz);
  quandoMexe((t) => {
    cones.forEach((c, i) => { c.rotation.z = Math.sin(t * 1.4 + i) * 0.5; c.material.opacity = 0.16 + (Math.sin(t * 4 + i * 2) + 1) * 0.08; });
    luz.color.setHSL((t * 0.08) % 1, 0.9, 0.6);
  });
  g.position.set(x, 0, z);
  g.rotation.y = Math.PI;  // telão virado pro sul, de frente pro pátio
  return g;
}

// ---------- viaduto: a avenida sobe por cima e, embaixo, no nível do pátio, um vão coberto com pilares
// liga a pé o Parque do Povo ao Parque Evaldo Cruz
export function viaduto(x, z, angAvenida, { vao = 24, rampa = 14, alto = 3.2, larg = 15, ladoGrade = 0 } = {}) {
  const g = new THREE.Group();
  const concreto = new THREE.MeshLambertMaterial({ color: 0xd9d2c6 });
  const asfalto = new THREE.MeshLambertMaterial({ color: 0x3a3452 });
  const escuro = new THREE.MeshLambertMaterial({ color: 0x241d33 });
  const faixa = new THREE.MeshLambertMaterial({ color: 0xffd27a, emissive: 0x6b4a10 });
  // tabuleiro sobre o vão
  const tab = new THREE.Mesh(new THREE.BoxGeometry(vao, 1.2, larg), concreto);
  tab.position.y = alto - 0.6; tab.castShadow = true; tab.receiveShadow = true;
  const pista = new THREE.Mesh(new THREE.BoxGeometry(vao, 0.05, larg - 0.5), asfalto);
  pista.position.y = alto + 0.03;
  g.add(tab, pista);
  // rampas subindo e descendo nas duas pontas
  const ang = Math.atan2(alto, rampa), compr = Math.hypot(alto, rampa);
  for (const lado of [-1, 1]) {
    const r = new THREE.Group();
    const corpo = new THREE.Mesh(new THREE.BoxGeometry(compr, 1.2, larg), concreto);
    corpo.position.y = -0.6; corpo.castShadow = true;
    const p = new THREE.Mesh(new THREE.BoxGeometry(compr, 0.05, larg - 0.5), asfalto);
    p.position.y = 0.03;
    r.add(corpo, p);
    // tracejado no meio da pista
    for (let d = -compr / 2 + 2; d < compr / 2 - 2; d += 7) {
      const t = new THREE.Mesh(new THREE.BoxGeometry(3, 0.06, 0.35), faixa); t.position.set(d, 0.07, 0); r.add(t);
    }
    r.position.set(lado * (vao / 2 + rampa / 2), alto / 2, 0);
    r.rotation.z = -lado * ang;
    g.add(r);
    // parede de contenção fechando a rampa até o chão (não dá pra passar por baixo dela)
    const forma = new THREE.Shape([new THREE.Vector2(0, 0), new THREE.Vector2(rampa, 0), new THREE.Vector2(0, alto)]);
    const cunha = new THREE.Mesh(new THREE.ExtrudeGeometry(forma, { depth: larg, bevelEnabled: false }), concreto);
    cunha.geometry.translate(0, 0, -larg / 2);
    if (lado < 0) cunha.rotation.y = Math.PI;
    cunha.position.set(lado * vao / 2, 0, 0);
    g.add(cunha);
  }
  for (let d = -vao / 2 + 2; d < vao / 2 - 2; d += 7) {
    const t = new THREE.Mesh(new THREE.BoxGeometry(3, 0.06, 0.35), faixa); t.position.set(d, alto + 0.07, 0); g.add(t);
  }
  // beiradas do viaduto: mureta de concreto; do lado do parque cercado, a grade dele continua por cima
  for (const lado of [-1, 1]) {
    if (lado === ladoGrade) {
      g.add(grade([[-vao / 2, lado * (larg / 2 - 0.2)], [vao / 2, lado * (larg / 2 - 0.2)]], [], { fechado: false, base: alto }));
      continue;
    }
    const mureta = new THREE.Mesh(new THREE.BoxGeometry(vao, 1, 0.35), concreto);
    mureta.position.set(0, alto + 0.5, lado * (larg / 2 - 0.2));
    mureta.castShadow = true;
    g.add(mureta);
  }
  // embaixo: vão coberto, chão do pátio e pilares
  const chao = new THREE.Mesh(new THREE.BoxGeometry(vao, 0.05, larg), new THREE.MeshLambertMaterial({ color: 0x8f8798 }));
  chao.position.y = 0.2;
  const teto = new THREE.Mesh(new THREE.BoxGeometry(vao, 0.1, larg - 0.4), escuro);
  teto.position.y = alto - 1.25;
  g.add(chao, teto);
  const pilar = new THREE.BoxGeometry(0.9, alto - 1.2, 0.9);
  for (let d = -vao / 2 + 4; d <= vao / 2 - 4; d += 6) {
    for (const lado of [-1, 1]) {
      const p = new THREE.Mesh(pilar, concreto);
      p.position.set(d, (alto - 1.2) / 2, lado * (larg / 2 - 1.2));
      p.castShadow = true;
      g.add(p);
    }
  }
  // o vão é aberto dos dois lados: é por ele que se passa a pé do pátio pro Evaldo Cruz
  // luz quente embaixo do tabuleiro, entre os pilares
  const luz = new THREE.MeshBasicMaterial({ color: 0xffc46b });
  for (let d = -vao / 2 + 7; d <= vao / 2 - 7; d += 6) {
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.08, 0.5), luz);
    lamp.position.set(d, alto - 1.3, 0);
    g.add(lamp);
  }
  const brilho = new THREE.PointLight(0xffb25c, 260, 2 * vao, 1.6);
  brilho.position.set(0, alto - 1.6, 0);
  g.add(brilho);
  g.rotation.y = -THREE.MathUtils.degToRad(angAvenida);
  g.position.set(x, 0, z);
  return g;
}

// ---------- rua que chega no viaduto por cima: sobe numa rampa maciça até o nível da avenida
// (x, z) = onde a rua encontra a avenida; (dx, dz) = direção da rua saindo dali; h = altura da avenida nesse ponto
export function acessoViaduto(x, z, dx, dz, h, largura, borda, rampa) {
  const g = new THREE.Group();
  const concreto = new THREE.MeshLambertMaterial({ color: 0xd9d2c6 });
  const asfalto = new THREE.MeshLambertMaterial({ color: 0x3a3452 });
  // borda: distância, ao longo da rua, do eixo da avenida até a beira do tabuleiro
  const desce = rampa * h;                           // mesmo caimento das rampas da avenida
  // perfil: maciço até a beira do tabuleiro e depois a rampa até o chão
  const perfil = new THREE.Shape([new THREE.Vector2(0, 0), new THREE.Vector2(borda + desce, 0),
                                  new THREE.Vector2(borda, h), new THREE.Vector2(0, h)]);
  const corpo = new THREE.ExtrudeGeometry(perfil, { depth: largura + 1.5, bevelEnabled: false });
  corpo.translate(0, 0, -(largura + 1.5) / 2);
  const m = new THREE.Mesh(corpo, concreto);
  m.castShadow = true; m.receiveShadow = true;
  g.add(m);
  // pista por cima
  const pista = new THREE.Shape([new THREE.Vector2(0, -largura / 2), new THREE.Vector2(borda, -largura / 2),
                                 new THREE.Vector2(borda, largura / 2), new THREE.Vector2(0, largura / 2)]);
  const topo = new THREE.Mesh(new THREE.ShapeGeometry(pista), asfalto);
  topo.rotation.x = -Math.PI / 2; topo.position.y = h + 0.04;
  const inclinada = new THREE.Mesh(new THREE.PlaneGeometry(Math.hypot(desce, h), largura), asfalto);
  inclinada.rotation.order = 'YXZ';
  inclinada.rotation.x = -Math.PI / 2;
  inclinada.rotation.y = -Math.atan2(h, desce);
  inclinada.position.set(borda + desce / 2, h / 2 + 0.04, 0);
  g.add(topo, inclinada);
  g.rotation.y = -Math.atan2(dz, dx);
  g.position.set(x, 0, z);
  return g;
}

// ---------- grade em volta de um parque (com portão aberto onde um caminho atravessa)
export function grade(anel, portoes = [], { altura = 2, passo = 2.4, fechado = true, base = 0, pular = () => false } = {}) {
  const g = new THREE.Group();
  const postes = [], barras = [];
  const livre = (x, z) => portoes.every(([px, pz]) => Math.hypot(x - px, z - pz) > 3);
  for (let i = 0; i < (fechado ? anel.length : anel.length - 1); i++) {
    const [x1, z1] = anel[i], [x2, z2] = anel[(i + 1) % anel.length];
    const len = Math.hypot(x2 - x1, z2 - z1), n = Math.max(1, Math.round(len / passo));
    for (let k = 0; k < n; k++) {
      const a = k / n, b = (k + 1) / n;
      const ax = x1 + (x2 - x1) * a, az = z1 + (z2 - z1) * a, bx = x1 + (x2 - x1) * b, bz = z1 + (z2 - z1) * b;
      if (!livre((ax + bx) / 2, (az + bz) / 2) || pular((ax + bx) / 2, (az + bz) / 2)) continue;
      postes.push([ax, az]);
      for (const y of [base + 0.35, base + altura - 0.15]) barras.push(new THREE.Vector3(ax, y, az), new THREE.Vector3(bx, y, bz));
      // grades verticais entre os postes
      for (let t = 0.2; t < 1; t += 0.2) {
        const vx = ax + (bx - ax) * t, vz = az + (bz - az) * t;
        barras.push(new THREE.Vector3(vx, base + 0.05, vz), new THREE.Vector3(vx, base + altura - 0.1, vz));
      }
    }
  }
  const ferro = new THREE.MeshLambertMaterial({ color: 0x2f5a3f });
  const poste = new THREE.InstancedMesh(new THREE.BoxGeometry(0.18, altura, 0.18), ferro, postes.length);
  const m = new THREE.Matrix4();
  postes.forEach(([x, z], i) => poste.setMatrixAt(i, m.makeTranslation(x, base + altura / 2, z)));
  g.add(poste);
  g.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(barras),
    new THREE.LineBasicMaterial({ color: 0x2f5a3f })));
  return g;
}

// ---------- beira do pátio rebaixado do Parque do Povo
// Na beira encostada na avenida, a laje dela avança sobre o pátio com pilares e luz quente embaixo;
// no resto da volta, muro de arrimo com guarda-corpo. fundo < 0 é o nível do pátio.
export function beiraPatio(anel, fundo, ehAvenida, { balanco = 5.5 } = {}) {
  const g = new THREE.Group();
  const concreto = new THREE.MeshLambertMaterial({ color: 0xd9d2c6 });
  const laje = new THREE.MeshLambertMaterial({ color: 0xcfc6b8 });
  const ferro = new THREE.MeshLambertMaterial({ color: 0x8c8aa0 });
  const luz = new THREE.MeshBasicMaterial({ color: 0xffc46b });
  const H = -fundo;
  const pilar = new THREE.BoxGeometry(1, H - 0.6, 1);
  let luzes = 0;
  for (let i = 0; i < anel.length; i++) {
    const [x1, z1] = anel[i], [x2, z2] = anel[(i + 1) % anel.length];
    const dx = x2 - x1, dz = z2 - z1, len = Math.hypot(dx, dz);
    if (len < 0.5) continue;
    const ux = dx / len, uz = dz / len;
    // normal apontando pra dentro do pátio
    let nx = -uz, nz = ux;
    const mx = (x1 + x2) / 2, mz = (z1 + z2) / 2;
    if (!dentroAnel([mx + nx, mz + nz], anel)) { nx = -nx; nz = -nz; }
    const ang = Math.atan2(dz, dx);
    const peca = (geo, mat, cx, cy, cz) => {
      const m = new THREE.Mesh(geo, mat); m.position.set(cx, cy, cz); m.rotation.y = -ang; m.castShadow = true; m.receiveShadow = true; g.add(m); return m;
    };
    if (ehAvenida(mx, mz)) {
      // laje em balanço sobre o pátio
      peca(new THREE.BoxGeometry(len + 0.4, 0.6, balanco), laje, mx + nx * balanco / 2, -0.3, mz + nz * balanco / 2);
      // mureta na beira da laje
      peca(new THREE.BoxGeometry(len + 0.4, 0.9, 0.35), concreto, mx + nx * (balanco - 0.2), 0.45, mz + nz * (balanco - 0.2));
      // pilares e luzes embaixo
      const n = Math.max(1, Math.floor(len / 6));
      for (let k = 0; k <= n; k++) {
        const t = n ? k / n : 0.5, px = x1 + dx * t + nx * (balanco - 0.8), pz = z1 + dz * t + nz * (balanco - 0.8);
        peca(pilar, concreto, px, fundo + (H - 0.6) / 2, pz);
        if (k < n) {
          const lx = x1 + dx * (t + 0.5 / n) + nx * balanco / 2, lz = z1 + dz * (t + 0.5 / n) + nz * balanco / 2;
          peca(new THREE.BoxGeometry(2, 0.08, 0.5), luz, lx, -0.65, lz);
          if (luzes++ % 4 === 0) {
            const p = new THREE.PointLight(0xffb25c, 90, 22, 1.6); p.position.set(lx, -1.2, lz); g.add(p);
          }
        }
      }
      // parede de fundo, recuada embaixo da avenida
      peca(new THREE.BoxGeometry(len + 0.4, H, 0.4), concreto, mx, fundo / 2, mz);
    } else {
      // muro de arrimo e guarda-corpo
      peca(new THREE.BoxGeometry(len + 0.4, H, 0.5), concreto, mx, fundo / 2, mz);
      peca(new THREE.BoxGeometry(len, 0.1, 0.1), ferro, mx, 1, mz);
    }
  }
  return g;
}

function dentroAnel([x, z], anel) {
  let d = false;
  for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) {
    const [xi, zi] = anel[i], [xj, zj] = anel[j];
    if ((zi > z) !== (zj > z) && x < (xj - xi) * (z - zi) / (zj - zi) + xi) d = !d;
  }
  return d;
}

// ---------- faixas de pedestre: listras brancas atravessando a rua onde um caminho a cruza
export function faixasPedestre(cruzamentos) {
  const listras = [];
  for (const { x, z, ux, uz, largura } of cruzamentos) {
    // listras paralelas à rua, lado a lado de uma calçada à outra
    const nx = -uz, nz = ux;
    for (let d = -largura / 2 + 0.4; d <= largura / 2 - 0.4; d += 1) {
      listras.push({ x: x + nx * d, z: z + nz * d, ang: Math.atan2(uz, ux) });
    }
  }
  const m = new THREE.InstancedMesh(new THREE.BoxGeometry(3, 0.04, 0.5),
    new THREE.MeshLambertMaterial({ color: 0xf2f0f5, emissive: 0x2a2a33 }), listras.length);
  const mat = new THREE.Matrix4(), q = new THREE.Quaternion(), um = new THREE.Vector3(1, 1, 1);
  listras.forEach((l, i) => m.setMatrixAt(i, mat.compose(new THREE.Vector3(l.x, 0.16, l.z), q.setFromEuler(new THREE.Euler(0, -l.ang, 0)), um)));
  m.receiveShadow = true;
  return m;
}
