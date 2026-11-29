const chat = document.querySelector('.turma-chat');
const lista = chat.querySelector('.mensagens');
const formulario = chat.querySelector('.turma-chat-form');
const vazio = chat.querySelector('.vazio');
const novasMensagens = chat.querySelector('.turma-chat-novas');
const csrf = chat.querySelector('input[name=csrf]')?.value;
const tema = chat.dataset.tema || '0';
chat.classList.add('com-js');
let buscando = false;
let ultimoReconhecido = 0;
let reconhecendo = false;

function noFim() {
  if (!formulario) return false;
  const posicao = formulario.getBoundingClientRect();
  return posicao.top >= 0 && posicao.top < window.innerHeight - 65;
}

const ultimoId = () => Number(lista.lastElementChild?.dataset.id || 0);

async function marcarLidas() {
  const ate = ultimoId();
  if (!ate || ate <= ultimoReconhecido || !noFim() || reconhecendo || document.hidden) return;
  reconhecendo = true;
  try {
    const r = await fetch(chat.dataset.lidas, {
      method: 'POST', body: new URLSearchParams({ csrf, ate, tema })
    });
    if (r.ok) ultimoReconhecido = ate;
  } catch {
    // A próxima verificação tenta gravar novamente.
  } finally { reconhecendo = false; }
}

function atualizarControles() {
  for (const botao of lista.querySelectorAll('.responder-msg[hidden]')) botao.hidden = !formulario;
}

function inserir(html) {
  const template = document.createElement('template');
  template.innerHTML = html;
  for (const item of [...template.content.children]) {
    if (!document.getElementById(item.id)) {
      lista.append(item);
      vazio.hidden = true;
    }
  }
  atualizarControles();
}

async function buscar(irAteFim = false) {
  if (buscando || document.hidden || !formulario) return;
  buscando = true;
  const jaEstavaNoFim = noFim();
  const antes = ultimoId();
  try {
    const url = new URL(chat.dataset.novas, location.href);
    url.searchParams.set('depois', antes);
    url.searchParams.set('html', 'sim');
    const r = await fetch(url, { headers: { Accept: 'application/json' } });
    if (!r.ok || r.redirected) return;
    inserir((await r.json()).html);
    if (ultimoId() > antes) {
      if (irAteFim || jaEstavaNoFim) {
        formulario.scrollIntoView({ block: 'nearest' });
      } else {
        novasMensagens.hidden = false;
      }
    }
    await marcarLidas();
  } catch {
    // A conversa tenta atualizar no próximo intervalo.
  } finally { buscando = false; }
}

lista.addEventListener('submit', async (ev) => {
  if (!ev.target.matches('.turma-reacoes') || !ev.submitter) return;
  ev.preventDefault();
  const form = ev.target;
  const dados = new FormData(form);
  dados.set('reacao', ev.submitter.value);
  ev.submitter.disabled = true;
  try {
    const r = await fetch(form.action, { method: 'POST', body: dados, headers: { Accept: 'application/json' } });
    if (!r.ok || r.redirected) return;
    const template = document.createElement('template');
    template.innerHTML = (await r.json()).html;
    const item = template.content.firstElementChild;
    if (!item) return;
    const antigo = form.closest('li');
    const tinhaFoco = form.contains(document.activeElement);
    item.classList.toggle('mostrar-acoes', antigo.classList.contains('mostrar-acoes'));
    antigo.replaceWith(item);
    atualizarControles();
    if (tinhaFoco) [...item.querySelectorAll('.turma-reacoes button')].find(b => b.value === dados.get('reacao'))?.focus();
  } catch {
    // A reação pode ser tentada novamente.
  } finally { ev.submitter.disabled = false; }
});

// Tocar e segurar (ou clique com o botão direito / Enter) abre as ações da mensagem, como no WhatsApp.
function abrirAcoes(item) {
  const abrir = !item.classList.contains('mostrar-acoes');
  for (const aberto of lista.querySelectorAll('.mostrar-acoes')) aberto.classList.remove('mostrar-acoes');
  if (abrir) {
    item.classList.add('mostrar-acoes');
    navigator.vibrate?.(15);
  }
}
let segurando = null;
let inicio = null;
const cancelarToque = () => { clearTimeout(segurando); segurando = null; };
lista.addEventListener('pointerdown', (ev) => {
  const item = ev.target.closest('.msg');
  if (!item || ev.target.closest('.turma-msg-acoes') || (ev.pointerType === 'mouse' && ev.button !== 0)) return;
  inicio = { x: ev.clientX, y: ev.clientY };
  cancelarToque();
  segurando = setTimeout(() => { segurando = null; item.dataset.segurou = '1'; abrirAcoes(item); }, 450);
});
lista.addEventListener('pointermove', (ev) => {
  if (segurando && inicio && Math.hypot(ev.clientX - inicio.x, ev.clientY - inicio.y) > 10) cancelarToque();
});
for (const tipo of ['pointerup', 'pointercancel', 'pointerleave']) lista.addEventListener(tipo, cancelarToque);
lista.addEventListener('contextmenu', (ev) => {
  const item = ev.target.closest('.msg');
  if (!item || ev.target.closest('.turma-msg-acoes')) return;
  ev.preventDefault();
  if (item.dataset.segurou) { delete item.dataset.segurou; return; }
  abrirAcoes(item);
});
lista.addEventListener('keydown', (ev) => {
  if ((ev.key === 'Enter' || ev.key === ' ') && ev.target.matches('.msg')) { ev.preventDefault(); abrirAcoes(ev.target); }
  if (ev.key === 'Escape') for (const aberto of lista.querySelectorAll('.mostrar-acoes')) aberto.classList.remove('mostrar-acoes');
});
document.addEventListener('click', (ev) => {
  const item = ev.target.closest('.msg');
  if (item?.dataset.segurou) { delete item.dataset.segurou; return; }
  if (!ev.target.closest('.mostrar-acoes')) for (const aberto of lista.querySelectorAll('.mostrar-acoes')) aberto.classList.remove('mostrar-acoes');
});

if (formulario) {
  const resposta = formulario.querySelector('.turma-resposta-ativa');
  const status = formulario.querySelector('[role=status]');
  const texto = formulario.elements.texto;
  const limparResposta = () => {
    formulario.elements.resposta.value = '';
    resposta.hidden = true;
  };
  resposta.querySelector('button').addEventListener('click', limparResposta);
  atualizarControles();
  lista.addEventListener('click', (ev) => {
    const botao = ev.target.closest('.responder-msg');
    if (!botao) return;
    const item = botao.closest('li');
    formulario.elements.resposta.value = item.dataset.id;
    resposta.querySelector('span').textContent = `Respondendo a ${item.dataset.autor}: ${item.querySelector('.turma-msg-texto').textContent.slice(0, 100)}`;
    resposta.hidden = false;
    item.classList.remove('mostrar-acoes');
    texto.focus();
  });
  formulario.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!texto.value.trim() || formulario.querySelector('[type=submit]').disabled) return;
    const dados = new FormData(formulario);
    ev.submitter.disabled = true;
    texto.readOnly = true;
    status.textContent = '';
    try {
      const r = await fetch(formulario.action, { method: 'POST', body: dados, headers: { Accept: 'application/json' } });
      if (!r.ok || r.redirected) throw new Error();
      formulario.reset();
      limparResposta();
      await buscar(true);
    } catch {
      status.textContent = 'A mensagem ficou aqui. Tenta enviar de novo.';
    } finally {
      ev.submitter.disabled = false;
      texto.readOnly = false;
      texto.focus();
    }
  });
  novasMensagens.addEventListener('click', () => {
    novasMensagens.hidden = true;
    requestAnimationFrame(marcarLidas);
  });
  const fim = new IntersectionObserver((entradas) => {
    if (entradas.some(e => e.isIntersecting)) marcarLidas();
  }, { rootMargin: '0px 0px -65px 0px' });
  fim.observe(formulario);
  setInterval(buscar, 5000);
}
