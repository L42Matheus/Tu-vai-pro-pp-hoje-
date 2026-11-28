const botao = document.querySelector('.auth-mostrar-senha');
if (botao) {
  const senha = document.getElementById(botao.getAttribute('aria-controls'));
  const aberto = botao.querySelector('.olho-aberto');
  const fechado = botao.querySelector('.olho-fechado');
  botao.hidden = false;
  botao.addEventListener('click', () => {
    const mostrar = senha.type === 'password';
    senha.type = mostrar ? 'text' : 'password';
    botao.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
    botao.setAttribute('aria-pressed', String(mostrar));
    aberto.toggleAttribute('hidden', mostrar);
    fechado.toggleAttribute('hidden', !mostrar);
  });
}
