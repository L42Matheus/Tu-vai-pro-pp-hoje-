"""Tu vai pro PP hoje? — app do São João de Campina Grande (versão 0.1)."""
import os
from datetime import timedelta

from flask import Flask

from . import db


def create_app(config: dict = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-troque-em-producao"),
        # No Railway, aponte DATABASE_PATH para um volume (ex.: /data/tuvai.sqlite3)
        DATABASE=os.environ.get("DATABASE_PATH") or os.path.join(app.instance_path, "tuvai.sqlite3"),
        PERMANENT_SESSION_LIFETIME=timedelta(days=400),
    )
    if config:
        app.config.update(config)

    app.teardown_appcontext(db.close_db)
    with app.app_context():
        db.init_db()

    from .routes import bp
    app.register_blueprint(bp)
    return app
