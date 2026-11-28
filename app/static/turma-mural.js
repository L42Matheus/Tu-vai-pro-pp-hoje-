const mural = document.querySelector('#publicar-na-turma');
const opcoes = mural.querySelector('#opcoes-mural');
const foto = mural.querySelector('#foto-mural');
function atualizarCampos() {
  const enquete = mural.elements.tipo.value === 'enquete';
  opcoes.hidden = !enquete;
  opcoes.querySelector('textarea').disabled = !enquete;
  foto.hidden = enquete;
  foto.querySelector('input').disabled = enquete;
}
mural.elements.tipo.addEventListener('change', atualizarCampos);
atualizarCampos();
