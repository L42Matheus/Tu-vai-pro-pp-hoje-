const chat = document.querySelector('.turma-chat');
const lista = chat.querySelector('.mensagens');
const formulario = chat.querySelector('.turma-chat-form');
const vazio = chat.querySelector('.vazio');
const novasMensagens = chat.querySelector('.turma-chat-novas');
const csrf = chat.querySelector('input[name=csrf]')?.value;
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
      method: 'POST', body: new URLSearchParams({ csrf, ate })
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
    const r = await fetch(`${chat.dataset.novas}?depois=${antes}&html=sim`, { headers: { Accept: 'application/json' } });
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
    const tinhaFoco = form.contains(document.activeElement);
    const controles = item.querySelector('.turma-reacoes');
    form.replaceWith(controles);
    if (tinhaFoco) [...controles.querySelectorAll('button')].find(b => b.value === dados.get('reacao'))?.focus();
  } catch {
    // A reação pode ser tentada novamente.
  } finally { ev.submitter.disabled = false; }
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
