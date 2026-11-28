"""Rodar localmente: python run.py  (abre em http://localhost:5050)"""
import os

from app import create_app

app = create_app({"LOGIN_DEMO_LOCAL": __name__ == "__main__" and not os.environ.get("RAILWAY_ENVIRONMENT")})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5050)), debug=os.environ.get("FLASK_DEBUG") == "1")
