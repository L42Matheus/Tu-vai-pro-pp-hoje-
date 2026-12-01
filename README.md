# aPPZeiros

**Tu vai pro PP hoje?**

App do São João de Campina Grande – PB. **Versão 0.1** (protótipo funcional em Python: Flask + Postgres em produção, SQLite local).

> Quem vai, vai junto.

## Funcionalidades
| Tela | O que faz | Situação |
|---|---|---|
| Meu São João | Contador de presença no PP, calendário, conquistas, recompensas, arte pro story (SVG) | Implementado |
| Correio elegante | Mensagens prontas ou livres, recusar/retribuir, match | Simulação |
| Bora junto? | Entrar, sair e criar grupos | Simulação |
| Meu par de forró | Interesses e compatibilidade | Simulação |
| Passaporte junino | Missões, pontos, recompensas, circuitos | Simulação |
| Resenha do PP | Memes, curtidas, enquetes (inclusive "Tu vai pro PP hoje?" diária) | Protótipo |
| Bora, guia! | Roteiro por orçamento, horário e interesses (sem IA ainda) | Protótipo |

Cada navegador vira um usuário anônimo (cookie de sessão). Perfis, grupos, ofertas e roteiros são fictícios.

## Rodar localmente
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python run.py        # http://localhost:5050
.venv/bin/python -m pytest -q  # testes
```

## Deploy (Railway)
- Start: `gunicorn run:app` (ver `Procfile`)
- Banco: **SQLite** no volume do serviço web (`DATABASE_PATH=/data/tuvai.sqlite3`, volume montado em `/data`): deploys e merges não apagam nada. O log do app avisa se o arquivo estiver fora do volume.
- **Postgres (opcional, desligado):** o app também roda com Postgres, bastando `DATABASE_URL=${{Postgres.DATABASE_URL}}`. Na primeira subida com ele, se o Postgres estiver vazio, copia os dados do SQLite.
- **Voltar do Postgres pro SQLite:** com o Postgres ligado, tire `DATABASE_URL` e ponha `COPIAR_DO_POSTGRES_URL=${{Postgres.DATABASE_URL}}`. Na subida o app copia tudo do Postgres pro SQLite uma única vez (se o Postgres não responder, o app não sobe, pra não perder dados). Depois tire essa variável e desligue o Postgres.
- Variáveis: `SECRET_KEY` (obrigatória em produção, nunca troque: senão todo mundo é deslogado) e `DATABASE_PATH` (`/data/tuvai.sqlite3`). Mantenha o volume em `/data`: as fotos de perfil ficam em `/data/fotos`.
- Testes contra Postgres: `TEST_DATABASE_URL=postgresql://... python -m pytest -q`.

- Cadastro e recuperação por e-mail precisam de `AUTH_PUBLIC_URL` com a origem HTTPS do app, `SMTP_HOST` e `SMTP_FROM`. O envio usa SMTP com TLS implícito em `SMTP_PORT` (465 por padrão). Configure `SMTP_USER` e `SMTP_PASSWORD` se o servidor exigir autenticação.
- O botão do Google aparece quando `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET` estão configurados. Cadastre a URL HTTPS do app com o caminho `/entrar/google/retorno` como URI de redirecionamento.

## Próximas versões
- **0.2** Identidade: logotipo, RG Junino, cartões com foto, perfil.
- **0.3** Rede social: login, perfis reais, chat, grupos com mensagens.
- **0.4** Monetização: painel comercial, cupons, QR Codes, patrocinadores, pagamentos.
- **0.5** IA: guia com RAG, compatibilidade, moderação.
