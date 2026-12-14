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
