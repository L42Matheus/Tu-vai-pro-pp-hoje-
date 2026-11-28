// O toque e o trackpad usam a rolagem horizontal nativa.
const filtros = document.querySelector('.filtros-resenha');
const faixa = filtros.parentElement;
const voltar = faixa.querySelector('.seta-filtro-voltar');
const avancar = faixa.querySelector('.seta-filtro-avancar');
const ativo = filtros.querySelector('[aria-current="page"]');

function atualizarSetas() {
  const temRolagem = filtros.scrollWidth > faixa.clientWidth + 1;
  faixa.classList.toggle('com-setas', temRolagem);
  voltar.hidden = !temRolagem;
  avancar.hidden = !temRolagem;
  voltar.disabled = filtros.scrollLeft <= 1;
  avancar.disabled = filtros.scrollLeft >= filtros.scrollWidth - filtros.clientWidth - 1;
}

function mostrarFiltroAtivo() {
  atualizarSetas();
  if (ativo) {
    const area = filtros.getBoundingClientRect();
    const limite = ativo.getBoundingClientRect();
    if (limite.right > area.right) filtros.scrollLeft += limite.right - area.right + 6;
  }
  atualizarSetas();
}

function mover(sentido) {
  const reduzirMovimento = matchMedia('(prefers-reduced-motion: reduce)').matches;
  filtros.scrollBy({ left: sentido * filtros.clientWidth * .8, behavior: reduzirMovimento ? 'instant' : 'smooth' });
}

voltar.addEventListener('click', () => mover(-1));
avancar.addEventListener('click', () => mover(1));
filtros.addEventListener('scroll', atualizarSetas, { passive: true });
new ResizeObserver(atualizarSetas).observe(faixa);
mostrarFiltroAtivo();
document.fonts?.ready.then(atualizarSetas);

filtros.addEventListener('wheel', (event) => {
  if (event.ctrlKey || event.shiftKey || event.deltaX || !event.deltaY) return;
  const unidade = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? filtros.clientWidth : 1;
  const antes = filtros.scrollLeft;
  filtros.scrollLeft += event.deltaY * unidade;
  if (filtros.scrollLeft !== antes) event.preventDefault();
}, { passive: false });

filtros.addEventListener('keydown', (event) => {
  const link = event.target.closest('a');
  if (!link) return;
  const vizinho = event.key === 'ArrowRight' ? link.nextElementSibling :
                  event.key === 'ArrowLeft' ? link.previousElementSibling : null;
  if (vizinho) {
    event.preventDefault();
    vizinho.focus();
  }
});

let origem = null;
let arrastou = false;
filtros.addEventListener('pointerdown', (event) => {
  if (event.pointerType !== 'mouse' || event.button !== 0) return;
  origem = { x: event.clientX, scroll: filtros.scrollLeft };
  arrastou = false;
});
filtros.addEventListener('dragstart', (event) => event.preventDefault());
filtros.addEventListener('pointermove', (event) => {
  if (!origem || event.pointerType !== 'mouse') return;
  if (!event.buttons) { origem = null; return; }
  const distancia = event.clientX - origem.x;
  if (!arrastou && Math.abs(distancia) < 5) return;
  arrastou = true;
  filtros.setPointerCapture(event.pointerId);
  filtros.classList.add('arrastando');
  filtros.scrollLeft = origem.scroll - distancia;
});
function terminarArrasto() {
  origem = null;
  filtros.classList.remove('arrastando');
}
window.addEventListener('pointerup', terminarArrasto);
filtros.addEventListener('pointercancel', terminarArrasto);
filtros.addEventListener('click', (event) => {
  if (arrastou && event.detail) event.preventDefault();
  arrastou = false;
});
