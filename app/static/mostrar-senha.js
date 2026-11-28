const botao = document.querySelector('.auth-mostrar-senha');
if (botao) {
  const senha = document.getElementById(botao.getAttribute('aria-controls'));
  botao.hidden = false;
  botao.addEventListener('click', () => {
    const mostrar = senha.type === 'password';
    senha.type = mostrar ? 'text' : 'password';
    botao.textContent = mostrar ? 'Ocultar senha' : 'Mostrar senha';
  });
}
