// PP City: mapa real (OpenFreeMap / OpenStreetMap) com as cores do PPzeiros, prédios em 3D e os pontos do PP.
const area = document.querySelector('.pp-city');
const ESTILO = 'https://tiles.openfreemap.org/styles/liberty';
const CORES = {
  fundo: '#2a2147', quadra: '#33295a', parque: '#2f8a57', agua: '#2e6fe0',
  rua: '#f4e7cf', ruaBorda: '#16112b', predio: '#4a3c7a', predio3d: '#5b4a94', texto: '#ffffff', halo: '#16112b',
};
const centro = [Number(area.dataset.centroLon), Number(area.dataset.centroLat)];
const admin = area.dataset.admin === 'sim';
const aviso = area.querySelector('.pp-city-aviso');
const marcadores = new Map();
const escondidos = new Set();

const map = new maplibregl.Map({
  container: 'pp-city-mapa', style: ESTILO, center: centro, zoom: 16, pitch: 55, bearing: -20,
  maxPitch: 70, attributionControl: { compact: true },
});
map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');
map.addControl(new maplibregl.GeolocateControl({ trackUserLocation: true }), 'top-right');

const demorou = setTimeout(() => { if (!map.isStyleLoaded()) aviso.hidden = false; }, 9000);

// Pinta o mapa pronto com as cores do app: noite junina, parques verdes, ruas claras.
function pintar() {
  for (const camada of map.getStyle().layers) {
    const id = camada.id, fonte = camada['source-layer'] || '';
    const pinta = (prop, valor) => { try { map.setPaintProperty(id, prop, valor); } catch { /* camada sem essa propriedade */ } };
    if (camada.type === 'background') pinta('background-color', CORES.fundo);
    else if (camada.type === 'fill') {
      if (fonte === 'water') pinta('fill-color', CORES.agua);
      else if (fonte === 'park' || /grass|park|wood|forest|garden|pitch/.test(id)) pinta('fill-color', CORES.parque);
      else if (fonte === 'building') pinta('fill-color', CORES.predio);
      else pinta('fill-color', CORES.quadra);
    } else if (camada.type === 'line') {
      if (fonte === 'waterway') pinta('line-color', CORES.agua);
      else if (fonte === 'transportation') pinta('line-color', /casing/.test(id) ? CORES.ruaBorda : CORES.rua);
    } else if (camada.type === 'fill-extrusion') {
      pinta('fill-extrusion-color', CORES.predio3d);
      pinta('fill-extrusion-opacity', 0.9);
    } else if (camada.type === 'symbol') {
      pinta('text-color', CORES.texto);
      pinta('text-halo-color', CORES.halo);
    }
  }
}

function elementoDoPonto(p) {
  const el = document.createElement('button');
  el.type = 'button';
  el.className = `pp-city-pino tipo-${p.tipo}`;
  el.setAttribute('aria-label', `${p.tipo_nome}: ${p.nome}`);
  const emoji = document.createElement('span');
  emoji.textContent = p.emoji;
  el.append(emoji);
  return el;
}

function conteudoPopup(p) {
  const div = document.createElement('div');
  div.className = 'pp-city-popup';
  const titulo = document.createElement('b');
  titulo.textContent = `${p.emoji} ${p.nome}`;
  const tipo = document.createElement('small');
  tipo.textContent = p.tipo_nome;
  div.append(titulo, tipo);
  if (p.descricao) {
    const desc = document.createElement('p');
    desc.textContent = p.descricao;
    div.append(desc);
  }
  if (admin) {
    const apagar = document.createElement('button');
    apagar.type = 'button';
    apagar.className = 'botao fantasma mini';
    apagar.textContent = 'Apagar ponto';
    apagar.addEventListener('click', async () => {
      if (!confirm(`Apagar "${p.nome}" do mapa?`)) return;
      const r = await fetch(`${area.dataset.criar}/${p.id}/apagar`, { method: 'POST', headers: { 'X-CSRF': area.dataset.csrf } });
      if (r.ok) { marcadores.get(p.id)?.remove(); marcadores.delete(p.id); }
    });
    div.append(apagar);
  }
  return div;
}

function adicionar(p) {
  const marcador = new maplibregl.Marker({ element: elementoDoPonto(p), anchor: 'bottom' })
    .setLngLat([p.lon, p.lat])
    .setPopup(new maplibregl.Popup({ offset: 30, closeButton: false }).setDOMContent(conteudoPopup(p)))
    .addTo(map);
  marcador.tipo = p.tipo;
  if (escondidos.has(p.tipo)) marcador.getElement().hidden = true;
  marcadores.set(p.id, marcador);
}

async function carregarPontos() {
  try {
    const r = await fetch(area.dataset.pontos);
    const { pontos } = await r.json();
    pontos.forEach(adicionar);
    if (pontos.length > 1) {
      const caixa = new maplibregl.LngLatBounds();
      pontos.forEach(p => caixa.extend([p.lon, p.lat]));
      map.fitBounds(caixa, { padding: 60, pitch: 55, bearing: -20, maxZoom: 17, duration: 0 });
    } else if (pontos.length === 1) {
      map.jumpTo({ center: [pontos[0].lon, pontos[0].lat] });
    }
  } catch { /* o mapa continua sem os pontos */ }
}

map.on('load', () => { clearTimeout(demorou); aviso.hidden = true; pintar(); });
carregarPontos();

// Legenda: liga/desliga cada tipo de ponto
for (const botao of area.querySelectorAll('.pp-city-filtro')) {
  botao.addEventListener('click', () => {
    const tipo = botao.dataset.tipo;
    const mostrar = escondidos.has(tipo);
    mostrar ? escondidos.delete(tipo) : escondidos.add(tipo);
    botao.setAttribute('aria-pressed', String(mostrar));
    for (const m of marcadores.values()) if (m.tipo === tipo) m.getElement().hidden = !mostrar;
  });
}

// Moderação: marca um ponto tocando no mapa
if (admin) {
  const marcar = area.querySelector('.pp-city-marcar');
  const form = area.querySelector('.pp-city-form');
  let novo = null;
  let local = null;
  const parar = () => {
    marcar.setAttribute('aria-pressed', 'false');
    marcar.classList.remove('ativo');
    form.hidden = true;
    novo?.remove(); novo = null; local = null;
    map.getCanvas().style.cursor = '';
  };
  marcar.addEventListener('click', () => {
    const ligar = marcar.getAttribute('aria-pressed') !== 'true';
    if (!ligar) return parar();
    marcar.setAttribute('aria-pressed', 'true');
    marcar.classList.add('ativo');
    map.getCanvas().style.cursor = 'crosshair';
  });
  map.on('click', (ev) => {
    if (marcar.getAttribute('aria-pressed') !== 'true') return;
    local = ev.lngLat;
    novo?.remove();
    novo = new maplibregl.Marker({ color: '#ff6b1a' }).setLngLat(local).addTo(map);
    form.hidden = false;
    form.elements.nome.focus();
  });
  area.querySelector('.pp-city-cancelar').addEventListener('click', parar);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!local) return;
    const corpo = { nome: form.elements.nome.value, tipo: form.elements.tipo.value,
                    descricao: form.elements.descricao.value, lat: local.lat, lon: local.lng };
    const r = await fetch(area.dataset.criar, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': area.dataset.csrf }, body: JSON.stringify(corpo),
    });
    if (!r.ok) { alert('Não deu pra salvar. Confere o nome e se o ponto tá em Campina Grande.'); return; }
    adicionar((await r.json()).ponto);
    form.reset();
    parar();
  });
}
