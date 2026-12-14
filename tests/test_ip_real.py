"""IP real atrás do Cloudflare."""
from app.ip_real import IPRealCloudflare


def _ip(environ):
    visto = {}

    def app(env, start_response):
        visto["ip"] = env["REMOTE_ADDR"]
        return []

    IPRealCloudflare(app)(environ, lambda *a: None)
    return visto["ip"]


def test_usa_ip_da_pessoa_quando_vem_do_cloudflare():
    assert _ip({"REMOTE_ADDR": "172.70.1.2", "HTTP_CF_CONNECTING_IP": "200.10.20.30"}) == "200.10.20.30"
    assert _ip({"REMOTE_ADDR": "2606:4700::1", "HTTP_CF_CONNECTING_IP": "2804:14c::9"}) == "2804:14c::9"


def test_ignora_cabecalho_de_quem_nao_e_cloudflare():
    assert _ip({"REMOTE_ADDR": "200.10.20.30", "HTTP_CF_CONNECTING_IP": "1.2.3.4"}) == "200.10.20.30"


def test_ignora_valor_invalido():
    assert _ip({"REMOTE_ADDR": "172.70.1.2", "HTTP_CF_CONNECTING_IP": "lixo"}) == "172.70.1.2"


def test_endereco_antigo_vai_pro_dominio_oficial(tmp_path):
    from app import create_app
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"),
                      "AUTH_PUBLIC_URL": "https://appzeiros.com.br"})
    c = app.test_client()
    r = c.get("/meu-par?x=1", base_url="https://appzerios.up.railway.app")
    assert r.status_code == 301
    assert r.headers["Location"] == "https://appzeiros.com.br/meu-par?x=1"
    r = c.get("/", base_url="https://appzerios.up.railway.app")
    assert r.headers["Location"] == "https://appzeiros.com.br/"
    assert c.get("/", base_url="https://appzeiros.com.br").status_code == 200
