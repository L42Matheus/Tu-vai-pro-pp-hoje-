// O toque e o trackpad usam a rolagem horizontal nativa.
const filtros = document.querySelector('.filtros-resenha');
const ativo = filtros.querySelector('.ativo');
if (ativo) {
  ativo.setAttribute('aria-current', 'page');
  const excesso = ativo.getBoundingClientRect().right - filtros.getBoundingClientRect().right;
  if (excesso > 0) filtros.scrollLeft += excesso + 12;
}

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
