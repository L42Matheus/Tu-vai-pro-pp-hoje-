// PP City em 3D: maquete do Parque do Povo e arredores, montada com as formas reais do OpenStreetMap
// (app/static/pp-city/cena.json, gerado por tools/gerar_cena_pp_city.py). Estilo do mapa-eac.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { mergeGeometries } from 'three/addons/BufferGeometryUtils.js';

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
const marcadores = new Map();
const escondidos = new Set();
const chaoPlano = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);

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

function blocos(itens, corDe) {
  const porCor = new Map();
  for (const item of itens) {
    const [anel, ...buracos] = item.a;
    const g = new THREE.ExtrudeGeometry(forma(anel, buracos), { depth: item.h, bevelEnabled: false });
    g.rotateX(-Math.PI / 2);
    const cor = corDe(item);
    if (!porCor.has(cor)) porCor.set(cor, []);
    porCor.get(cor).push(g);
  }
  const grupo = new THREE.Group();
  for (const [cor, geos] of porCor) {
    const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshLambertMaterial({ color: cor }));
    m.castShadow = true;
    m.receiveShadow = true;
    grupo.add(m);
  }
  return grupo;
}

function ruas(lista) {
  const porTipo = { rua: [], caminho: [] };
  for (const r of lista) {
    const meia = r.l / 2;
    const destino = r.c === 'path' || r.c === 'track' ? porTipo.caminho : porTipo.rua;
    for (let i = 0; i < r.p.length - 1; i++) {
      const [x1, z1] = r.p[i], [x2, z2] = r.p[i + 1];
      const dx = x2 - x1, dz = z2 - z1, len = Math.hypot(dx, dz) || 1;
      const nx = -dz / len * meia, nz = dx / len * meia;
      const g = new THREE.BufferGeometry();
      const y = destino === porTipo.caminho ? 0.14 : 0.12;
      g.setAttribute('position', new THREE.Float32BufferAttribute([
        x1 + nx, y, z1 + nz, x2 + nx, y, z2 + nz, x2 - nx, y, z2 - nz,
        x1 + nx, y, z1 + nz, x2 - nx, y, z2 - nz, x1 - nx, y, z1 - nz,
      ], 3));
      g.computeVertexNormals();
      destino.push(g);
      // juntinha redonda pra não abrir buraco nas curvas
      const j = new THREE.CircleGeometry(meia, 8);
      j.rotateX(-Math.PI / 2);
      j.translate(x2, y, z2);
      const junta = j.toNonIndexed();
      junta.deleteAttribute('uv');
      destino.push(junta);
    }
  }
  const grupo = new THREE.Group();
  for (const [tipo, geos] of Object.entries(porTipo)) {
    if (!geos.length) continue;
    const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshLambertMaterial({ color: tipo === 'rua' ? CORES.rua : CORES.caminho, side: THREE.DoubleSide }));
    m.receiveShadow = true;
    grupo.add(m);
  }
  return grupo;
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
  const tronco = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.5, 0.7, 4, 6), new THREE.MeshLambertMaterial({ color: CORES.tronco }), pontos.length);
  const copa = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(3.6, 0), new THREE.MeshLambertMaterial({ color: CORES.copa, flatShading: true }), pontos.length);
  const m = new THREE.Matrix4();
  pontos.forEach(([x, z], i) => {
    const s = 0.8 + ((i * 37) % 10) / 20;
    tronco.setMatrixAt(i, m.compose(new THREE.Vector3(x, 2 * s, z), new THREE.Quaternion(), new THREE.Vector3(s, s, s)));
    copa.setMatrixAt(i, m.compose(new THREE.Vector3(x, 5.5 * s, z), new THREE.Quaternion(), new THREE.Vector3(s, s, s)));
  });
  copa.castShadow = true;
  const g = new THREE.Group();
  g.add(tronco, copa);
  return g;
}

function piramide(x, z) {
  const g = new THREE.Group();
  const corpo = new THREE.Mesh(new THREE.ConeGeometry(22, 34, 4), new THREE.MeshLambertMaterial({ color: CORES.piramide, flatShading: true }));
  corpo.rotation.y = Math.PI / 4;
  corpo.position.set(x, 17, z);
  corpo.castShadow = true;
  const base = new THREE.Mesh(new THREE.BoxGeometry(36, 1.4, 36), new THREE.MeshLambertMaterial({ color: 0xe8461e }));
  base.position.set(x, 0.6, z);
  g.add(base, corpo);
  // bandeirinhas saindo do topo
  const cores = [0xffc73a, 0xe63970, 0x1fa67a, 0x3b82f6, 0xff6b1a];
  for (let k = 0; k < 4; k++) {
    const ang = k * Math.PI / 2 + Math.PI / 4;
    const fim = new THREE.Vector3(x + Math.cos(ang) * 46, 2, z + Math.sin(ang) * 46);
    const ini = new THREE.Vector3(x, 33, z);
    for (let i = 1; i < 10; i++) {
      const t = i / 10;
      const p = ini.clone().lerp(fim, t);
      p.y -= Math.sin(t * Math.PI) * 3;
      const b = new THREE.Mesh(new THREE.ConeGeometry(0.9, 1.8, 3), new THREE.MeshBasicMaterial({ color: cores[(i + k) % 5] }));
      b.position.copy(p);
      b.rotation.x = Math.PI;
      g.add(b);
    }
  }
  return g;
}

function rotulo(texto, x, z, alto = false, altura = null) {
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
  const altura_tela = alto ? 0.026 : 0.021;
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
  cena3d.background = new THREE.Color(CORES.ceu);
  cena3d.fog = new THREE.Fog(CORES.ceu, 700, 1500);
  const r = dados.raio;
  const chao = new THREE.Mesh(new THREE.PlaneGeometry(r * 2, r * 2), new THREE.MeshLambertMaterial({ color: CORES.chao }));
  chao.rotation.x = -Math.PI / 2;
  chao.receiveShadow = true;
  cena3d.add(chao);
  [plano(dados.quadras, 0x463c74, 0.03), plano(dados.verdes, CORES.verde, 0.06), plano(dados.agua, CORES.agua, 0.09),
   plano(dados.patios || [], CORES.patio, 0.07)]
    .filter(Boolean).forEach(m => cena3d.add(m));
  cena3d.add(ruas(dados.ruas));
  cena3d.add(blocos(dados.quarteiroes, () => CORES.quarteirao));
  cena3d.add(blocos(dados.predios, (p) => CORES.predios[Math.abs(Math.round(p.a[0][0][0] * 7 + p.a[0][0][1])) % CORES.predios.length]));
  cena3d.add(arvores(dados.verdes));
  const pir = dados.nomes.find(n => n.nome === 'Pirâmide do Parque do Povo');
  if (pir) cena3d.add(piramide(pir.x, pir.z));
  // Só os nomes que ajudam a se achar; cada um numa altura pra não encavalar
  const nomes = {
    'Pirâmide do Parque do Povo': ['Pirâmide', 58], 'Parque do Povo': ['Parque do Povo', 26],
    'Parque Evaldo Cruz': ['Parque Evaldo Cruz', 30], 'Quadrilhódromo': ['Quadrilhódromo', 48],
    'Teatro Municipal Severino Cabral': ['Teatro Severino Cabral', 30],
  };
  for (const n of dados.nomes) {
    const [texto, altura] = nomes[n.nome] || [];
    if (!texto) continue;
    const pos = n.nome === 'Parque do Povo' ? [n.x, n.z + 70] : [n.x, n.z];  // o nome do parque fica no meio do pátio
    cena3d.add(rotulo(texto, pos[0], pos[1], texto !== 'Teatro Severino Cabral', altura));
  }
  cena3d.add(new THREE.HemisphereLight(0xfff1dc, 0x3a2f6a, 1.6));
  const sol = new THREE.DirectionalLight(0xffe2b8, 2.2);
  sol.position.set(-300, 420, 200);
  sol.castShadow = true;
  sol.shadow.mapSize.set(2048, 2048);
  Object.assign(sol.shadow.camera, { left: -r, right: r, top: r, bottom: -r, near: 10, far: 1400 });
  cena3d.add(sol);

  camera = new THREE.PerspectiveCamera(45, caixa.clientWidth / caixa.clientHeight, 2, 3000);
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
  controles.panSpeed = 1.4;
  controles.rotateSpeed = 0.7;
  controles.zoomSpeed = 1.2;
  controles.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE };
  controles.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
  controles.addEventListener('change', () => {
    controles.target.x = THREE.MathUtils.clamp(controles.target.x, -r, r);
    controles.target.z = THREE.MathUtils.clamp(controles.target.z, -r, r);
  });
  new ResizeObserver(() => {
    camera.aspect = caixa.clientWidth / caixa.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(caixa.clientWidth, caixa.clientHeight);
  }).observe(caixa);
  renderer.setAnimationLoop(() => { controles.update(); renderer.render(cena3d, camera); posicionarPinos(); });
}

// ---------- pinos (HTML por cima da maquete)
const camadaPinos = document.createElement('div');
camadaPinos.className = 'pp-city-pinos';
caixa.append(camadaPinos);
const v = new THREE.Vector3();

function posicionarPinos() {
  const w = caixa.clientWidth, h = caixa.clientHeight;
  for (const m of marcadores.values()) {
    v.set(m.x, 6, m.z).project(camera);
    const visivel = v.z < 1 && !escondidos.has(m.p.tipo) && Math.abs(v.x) < 1.2 && Math.abs(v.y) < 1.2;
    m.el.hidden = !visivel;
    if (visivel) {
      m.sx = (v.x + 1) / 2 * w;
      m.sy = (1 - v.y) / 2 * h;
      m.el.style.transform = `translate(${m.sx}px, ${m.sy}px) translate(-50%, -100%)`;
    }
  }
  if (aberto) {
    // a janelinha fica logo acima do pino, medindo onde o pino está de verdade na tela
    aberto.balao.hidden = aberto.m.el.hidden;
    if (!aberto.balao.hidden) {
      const base = camadaPinos.getBoundingClientRect(), pino = aberto.m.el.getBoundingClientRect();
      aberto.balao.style.transform = `translate(${pino.left + pino.width / 2 - base.left}px, ${pino.top - base.top - 8}px) translate(-50%, -100%)`;
    }
  }
}

let aberto = null;
function fecharBalao() { aberto?.balao.remove(); aberto = null; }

function balao(m) {
  fecharBalao();
  const p = m.p;
  const div = document.createElement('div');
  div.className = 'pp-city-popup pp-city-balao';
  const titulo = document.createElement('b');
  titulo.textContent = `${p.emoji} ${p.nome}`;
  const tipo = document.createElement('small');
  tipo.textContent = p.tipo_nome;
  div.append(titulo, tipo);
  if (p.da_galera) tipo.textContent += ' • marcado pela galera';
  if (p.descricao) { const d = document.createElement('p'); d.textContent = p.descricao; div.append(d); }
  if (p.whatsapp) {
    const zap = Object.assign(document.createElement('a'), { className: 'botao mini', href: p.whatsapp, target: '_blank', rel: 'noopener noreferrer', textContent: 'Chamar no WhatsApp' });
    div.append(zap);
  }
  if (admin || p.meu) {
    const apagar = document.createElement('button');
    apagar.type = 'button';
    apagar.className = 'botao fantasma mini';
    apagar.textContent = p.meu ? 'Apagar meu ponto' : 'Apagar ponto';
    apagar.addEventListener('click', async () => {
      if (!confirm(`Apagar "${p.nome}" do mapa?`)) return;
      const r = await fetch(`${area.dataset.base}/${p.id}/apagar`, { method: 'POST', headers: { 'X-CSRF': area.dataset.csrf } });
      if (r.ok) { m.el.remove(); marcadores.delete(p.id); fecharBalao(); montarLegenda(); }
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
}

function adicionar(p) {
  if (!conv) return;
  const [x, z] = conv.paraCena(p.lat, p.lon);
  const el = document.createElement('button');
  el.type = 'button';
  el.className = `pp-city-pino tipo-${p.tipo}`;
  el.setAttribute('aria-label', `${p.tipo_nome}: ${p.nome}`);
  const emoji = document.createElement('span');
  emoji.textContent = p.emoji;
  el.append(emoji);
  const m = { p, x, z, el };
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
    montarLegenda();
  } catch (e) {
    aviso.hidden = false;
    console.error(e);
  }
}
iniciar();

// Legenda/filtro: só os tipos que têm pino, com quantos tem de cada
const TIPOS = JSON.parse(area.dataset.tipos || '[]');
const legenda = area.querySelector('.pp-city-legenda');
function montarLegenda() {
  const contagem = {};
  for (const [id, m] of marcadores) if (id !== 'previa') contagem[m.p.tipo] = (contagem[m.p.tipo] || 0) + 1;
  legenda.replaceChildren();
  for (const [tipo, emoji, nome] of TIPOS) {
    if (!contagem[tipo]) continue;
    const botao = document.createElement('button');
    botao.type = 'button';
    botao.className = 'pp-city-filtro';
    botao.setAttribute('aria-pressed', String(!escondidos.has(tipo)));
    botao.innerHTML = `<span>${emoji}</span> `;
    botao.append(nome, Object.assign(document.createElement('b'), { textContent: contagem[tipo] }));
    botao.addEventListener('click', () => {
      const mostrar = escondidos.has(tipo);
      mostrar ? escondidos.delete(tipo) : escondidos.add(tipo);
      botao.setAttribute('aria-pressed', String(mostrar));
    });
    legenda.append(botao);
  }
  area.querySelector('.pp-city-filtros').hidden = !legenda.children.length;
}

// ---------- marcar ponto tocando na maquete (moderação = oficial; galera = aparece na hora e pode ser denunciado)
if (logado) {
  const marcar = area.querySelector('.pp-city-marcar');
  const form = area.querySelector('.pp-city-form');
  let local = null, previa = null, inicio = null;
  const parar = () => {
    marcar.setAttribute('aria-pressed', 'false');
    marcar.classList.remove('ativo');
    form.hidden = true;
    previa?.el.remove(); marcadores.delete('previa'); previa = null; local = null;
  };
  marcar.addEventListener('click', () => {
    if (marcar.getAttribute('aria-pressed') === 'true') return parar();
    marcar.setAttribute('aria-pressed', 'true');
    marcar.classList.add('ativo');
    form.hidden = false;
    form.querySelector('.pp-city-dica').hidden = false;
    caixa.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
  caixa.addEventListener('pointerdown', (ev) => { inicio = [ev.clientX, ev.clientY]; });
  caixa.addEventListener('pointerup', (ev) => {
    if (marcar.getAttribute('aria-pressed') !== 'true' || !inicio || !conv) return;
    if (Math.hypot(ev.clientX - inicio[0], ev.clientY - inicio[1]) > 6) return;  // foi arrasto, não toque
    const r = renderer.domElement.getBoundingClientRect();
    const ponteiro = new THREE.Vector2((ev.clientX - r.left) / r.width * 2 - 1, -(ev.clientY - r.top) / r.height * 2 + 1);
    const raio = new THREE.Raycaster();
    raio.setFromCamera(ponteiro, camera);
    const ponto = new THREE.Vector3();
    if (!raio.ray.intersectPlane(chaoPlano, ponto)) return;
    local = conv.paraLatLon(ponto.x, ponto.z);
    previa?.el.remove();
    previa = { p: { tipo: 'outro' }, x: ponto.x, z: ponto.z, el: Object.assign(document.createElement('span'), { className: 'pp-city-pino previa', textContent: '＋' }) };
    camadaPinos.append(previa.el);
    marcadores.set('previa', previa);
    form.hidden = false;
    form.querySelector('.pp-city-dica').hidden = true;
    form.elements.nome.focus({ preventScroll: true });
  });
  const limparPrevia = () => { marcadores.delete('previa'); };
  area.querySelector('.pp-city-cancelar').addEventListener('click', () => { limparPrevia(); parar(); });
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!local) { form.querySelector('.pp-city-dica').hidden = false; return; }
    const corpo = { nome: form.elements.nome.value, tipo: form.elements.tipo.value, descricao: form.elements.descricao.value,
                    whatsapp: form.elements.whatsapp?.value || '', ...local };
    const r = await fetch(area.dataset.criar, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': area.dataset.csrf }, body: JSON.stringify(corpo),
    });
    const erro = form.querySelector('.pp-city-erro');
    if (!r.ok) {
      let msg = 'Não deu pra salvar. Confere o nome e se o ponto tá dentro da maquete.';
      try { msg = (await r.json()).erro || msg; } catch { /* resposta sem JSON */ }
      erro.textContent = msg; erro.hidden = false;
      return;
    }
    erro.hidden = true;
    limparPrevia();
    adicionar((await r.json()).ponto);
    montarLegenda();
    form.reset();
    parar();
  });
}
document.addEventListener('click', (ev) => { if (aberto && !ev.target.closest('.pp-city-balao, .pp-city-pino')) fecharBalao(); });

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
  b.textContent = ligar ? '✕' : '⛶';
  b.setAttribute('aria-label', ligar ? 'Sair da tela cheia' : 'Tela cheia');
}
caixa.querySelector('.pp-city-botoes').addEventListener('click', (ev) => {
  const acao = ev.target.closest('button')?.dataset.acao;
  if (acao === 'mais') zoom(0.7);
  else if (acao === 'menos') zoom(1.45);
  else if (acao === 'centro' && inicial) voar(inicial.alvo, inicial.camera);
  else if (acao === 'tela') telaCheia(!caixa.classList.contains('tela-cheia'));
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && caixa.classList.contains('tela-cheia')) telaCheia(false); });
// marcar ponto precisa do formulário embaixo do mapa: sai da tela cheia
area.querySelector('.pp-city-marcar')?.addEventListener('click', () => telaCheia(false));
