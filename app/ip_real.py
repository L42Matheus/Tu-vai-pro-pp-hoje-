"""IP real de quem acessa quando o domínio passa pelo proxy do Cloudflare.

Com a nuvem laranja ligada, o caminho é: pessoa → Cloudflare → Railway → app.
O ProxyFix já troca o REMOTE_ADDR pelo IP que chegou no Railway, que nesse caso é
um servidor do Cloudflare (o mesmo pra muita gente). O Cloudflare manda o IP da
pessoa no cabeçalho CF-Connecting-IP. Só confiamos nele quando o pedido veio
mesmo de um endereço do Cloudflare; quem entra direto pelo *.up.railway.app não
consegue se passar por outro IP mandando esse cabeçalho.
"""
import ipaddress

# Faixas oficiais do Cloudflare (https://www.cloudflare.com/ips/).
FAIXAS_CLOUDFLARE = [ipaddress.ip_network(f) for f in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22",
    "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20",
    "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32",
    "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32",
)]


def do_cloudflare(ip):
    try:
        endereco = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(endereco in faixa for faixa in FAIXAS_CLOUDFLARE)


class IPRealCloudflare:
    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        real = (environ.get("HTTP_CF_CONNECTING_IP") or "").strip()
        if real and do_cloudflare(environ.get("REMOTE_ADDR", "")):
            try:
                ipaddress.ip_address(real)
                environ["REMOTE_ADDR"] = real
            except ValueError:
                pass
        return self.app(environ, start_response)
