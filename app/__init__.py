"""PPzeiros — app do São João de Campina Grande."""
import os
from datetime import timedelta

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from . import auth, db, pagamentos


def create_app(config: dict = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-troque-em-producao"),
        # No Railway, DATABASE_PATH aponta para o volume (/data/tuvai.sqlite3)
        DATABASE=os.environ.get("DATABASE_PATH") or os.path.join(app.instance_path, "tuvai.sqlite3"),
        # Postgres do Railway. Sem ele, usa o SQLite acima (local e testes).
        DATABASE_URL=os.environ.get("DATABASE_URL", ""),
        # Uma vez: traz os dados do Postgres de volta pro SQLite (ex.: ${{Postgres.DATABASE_URL}}).
        COPIAR_DO_POSTGRES_URL=os.environ.get("COPIAR_DO_POSTGRES_URL", ""),
        # Limpeza única dos dados de teste (roda uma vez por valor; ver app/limpeza.py)
        LIMPAR_DADOS_DE_TESTE=os.environ.get("LIMPAR_DADOS_DE_TESTE", ""),
        PERMANENT_SESSION_LIFETIME=timedelta(days=400),
        # Sem token, o Passe roda em modo demonstração (nada é cobrado)
        MP_ACCESS_TOKEN=os.environ.get("MP_ACCESS_TOKEN"),
        LOGIN_DEMO_LOCAL=False,
        AUTH_PUBLIC_URL=os.environ.get("AUTH_PUBLIC_URL", ""),
        # Bucket de fotos (Railway Storage Bucket / S3). Sem isso, as fotos ficam no banco.
        S3_ENDPOINT=os.environ.get("S3_ENDPOINT", ""),
        S3_BUCKET=os.environ.get("S3_BUCKET", ""),
        S3_REGION=os.environ.get("S3_REGION", "auto"),
        S3_ACCESS_KEY_ID=os.environ.get("S3_ACCESS_KEY_ID", ""),
        S3_SECRET_ACCESS_KEY=os.environ.get("S3_SECRET_ACCESS_KEY", ""),
        S3_URL_STYLE=os.environ.get("S3_URL_STYLE", "virtual-host"),
        SMTP_HOST=os.environ.get("SMTP_HOST", ""),
        SMTP_PORT=os.environ.get("SMTP_PORT", "465"),
        SMTP_USER=os.environ.get("SMTP_USER", ""),
        SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD", ""),
        SMTP_FROM=os.environ.get("SMTP_FROM", ""),
        # Google é uma alternativa ao login por e-mail.
        GOOGLE_CLIENT_ID=os.environ.get("GOOGLE_CLIENT_ID"),
        GOOGLE_CLIENT_SECRET=os.environ.get("GOOGLE_CLIENT_SECRET"),
        # Moderação: e-mails Google separados por vírgula e/ou uma chave de acesso
        MODERADORES=os.environ.get("MODERADORES", ""),
        # Verificação de identidade do Meu par (Didit). Sem isso, a verificação fica indisponível.
        DIDIT_API_KEY=os.environ.get("DIDIT_API_KEY", ""),
        DIDIT_WORKFLOW_ID=os.environ.get("DIDIT_WORKFLOW_ID", ""),
        DIDIT_WEBHOOK_SECRET=os.environ.get("DIDIT_WEBHOOK_SECRET", ""),
        MODERACAO_CHAVE=os.environ.get("MODERACAO_CHAVE", ""),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(os.environ.get("RAILWAY_ENVIRONMENT")),
        PREFERRED_URL_SCHEME="https" if os.environ.get("RAILWAY_ENVIRONMENT") else "http",
    )
    if config:
        app.config.update(config)
    # Fotos de perfil ficam ao lado do banco (no Railway: /data/fotos, dentro do volume)
    app.config.setdefault("FOTOS_DIR", os.environ.get("FOTOS_PATH") or os.path.join(
        os.path.dirname(os.path.abspath(app.config["DATABASE"])), "fotos"))
    os.makedirs(app.config["FOTOS_DIR"], exist_ok=True)
    app.config.setdefault("MAX_CONTENT_LENGTH", 4 * 1024 * 1024)

    # Railway fica atrás de um proxy: usa o host/esquema reais nas URLs externas e, só lá, o IP real
    # de quem acessa (vem no X-Forwarded-For). Fora do Railway o cabeçalho é ignorado pra ninguém se
    # passar por outro IP (ex.: 127.0.0.1 e o modo demonstração).
    no_railway = bool(os.environ.get("RAILWAY_ENVIRONMENT"))
    from .ip_real import IPRealCloudflare
    # Ordem: o ProxyFix roda primeiro (pega o IP que chegou no Railway) e, se esse IP for do
    # Cloudflare, o IPRealCloudflare troca pelo IP da pessoa (CF-Connecting-IP).
    app.wsgi_app = ProxyFix(IPRealCloudflare(app.wsgi_app), x_for=1 if no_railway else 0, x_proto=1, x_host=1)
    from . import compressao
    compressao.ligar(app)
    _redirecionar_endereco_antigo(app)
    app.extensions["pagamentos"] = pagamentos.criar_provedor(app.config)
    from . import armazenamento
    app.extensions.setdefault("armazenamento", armazenamento.criar(app.config))
    app.extensions["google"] = auth.criar_google(app.config)

    app.teardown_appcontext(db.close_db)

    @app.after_request
    def paginas_sempre_frescas(resp):
        # Ao voltar no navegador, a página é buscada de novo: contadores de curtida e
        # comentário, mensagens novas etc. não ficam com o número antigo.
        if resp.mimetype == "text/html" and "Cache-Control" not in resp.headers:
            resp.headers["Cache-Control"] = "private, no-store"
        return resp
    with app.app_context():
        db.init_db()

    from .artes import bp as artes_bp
    from .cartas import bp as cartas_bp
    from .feed import bp as feed_bp
    from .moderacao import bp as moderacao_bp
    from .market import bp as market_bp
    from .city import bp as city_bp
    from .lojista import bp as lojista_bp
    from .verificacao import bp as verificacao_bp
    from .passe import bp as passe_bp
    from .turmas import bp as turmas_bp
    from .routes import bp
    app.register_blueprint(bp)
    app.register_blueprint(passe_bp)
    from . import contas_email
    app.register_blueprint(auth.bp)
    app.register_blueprint(cartas_bp)
    app.register_blueprint(turmas_bp)
    app.register_blueprint(artes_bp)
    app.register_blueprint(feed_bp)
    app.register_blueprint(moderacao_bp)
    app.register_blueprint(market_bp)
    app.register_blueprint(city_bp)
    app.register_blueprint(lojista_bp)
    app.register_blueprint(verificacao_bp)
    return app


def _redirecionar_endereco_antigo(app):
    """Quem abre pelo endereço *.up.railway.app vai pro domínio oficial (AUTH_PUBLIC_URL).

    Assim o login com Google (que só volta pro domínio oficial) e os cookies ficam num lugar só.
    """
    from urllib.parse import urlparse

    from flask import redirect, request

    @app.before_request
    def _ir_pro_dominio_oficial():
        oficial = app.config.get("AUTH_PUBLIC_URL") or ""
        host_oficial = urlparse(oficial).netloc
        host = (request.host or "").split(":")[0].lower()
        if host_oficial and host.endswith(".up.railway.app") and host != host_oficial:
            return redirect(oficial.rstrip("/") + request.full_path.rstrip("?"), code=301)
        return None
