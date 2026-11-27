"""Provedores de pagamento Pix.

- MercadoPago: usado quando a variável MP_ACCESS_TOKEN está definida.
- Simulado: modo demonstração, nenhum dinheiro é cobrado (padrão sem token).

Os dois devolvem o mesmo formato, então as telas não sabem qual está ativo.
"""
from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

MP_API = "https://api.mercadopago.com"

# status internos
PENDENTE, APROVADO, CANCELADO, EXPIRADO = "pendente", "aprovado", "cancelado", "expirado"

_STATUS_MP = {
    "approved": APROVADO,
    "pending": PENDENTE, "in_process": PENDENTE, "authorized": PENDENTE,
    "cancelled": CANCELADO, "rejected": CANCELADO, "refunded": CANCELADO, "charged_back": CANCELADO,
}


class ErroPagamento(Exception):
    pass


@dataclass
class Cobranca:
    externo_id: str
    status: str
    pix_copia_cola: str
    qr_base64: Optional[str]  # PNG em base64 (o simulado não gera imagem)
    expira_em: str


class ProvedorSimulado:
    nome = "simulado"
    demonstracao = True

    def criar_pix(self, valor_centavos: int, descricao: str, email: str,
                  referencia: str, notificacao_url: Optional[str]) -> Cobranca:
        expira = datetime.now(timezone.utc) + timedelta(minutes=30)
        codigo = "00020126DEMO-TUVAI-" + secrets.token_hex(12).upper() + f"5204000053039865404{valor_centavos / 100:.2f}"
        return Cobranca(f"sim_{uuid.uuid4().hex[:16]}", PENDENTE, codigo, None, expira.isoformat())

    def consultar(self, externo_id: str) -> str:
        # No modo simulado o status só muda pelo botão "simular pagamento".
        return PENDENTE

    def reembolsar(self, externo_id: str) -> None:
        return None


class ProvedorMercadoPago:
    nome = "mercadopago"
    demonstracao = False

    def __init__(self, token: str, timeout: float = 15):
        self.token = token
        self.timeout = timeout

    def _req(self, metodo: str, caminho: str, corpo: Optional[dict] = None, chave: Optional[str] = None) -> dict:
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(MP_API + caminho, data=dados, method=metodo)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Content-Type", "application/json")
        if chave:
            req.add_header("X-Idempotency-Key", chave)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode(errors="replace")[:300]
            raise ErroPagamento(f"Mercado Pago respondeu {e.code}: {detalhe}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise ErroPagamento(f"Sem conexão com o Mercado Pago: {e}") from e

    def criar_pix(self, valor_centavos: int, descricao: str, email: str,
                  referencia: str, notificacao_url: Optional[str]) -> Cobranca:
        expira = datetime.now(timezone.utc) + timedelta(minutes=30)
        corpo = {
            "transaction_amount": round(valor_centavos / 100, 2),
            "description": descricao,
            "payment_method_id": "pix",
            "payer": {"email": email},
            "external_reference": referencia,
            "date_of_expiration": expira.strftime("%Y-%m-%dT%H:%M:%S.000+00:00"),
        }
        if notificacao_url:
            corpo["notification_url"] = notificacao_url
        r = self._req("POST", "/v1/payments", corpo, chave=f"tuvai-{referencia}")
        dados = (r.get("point_of_interaction") or {}).get("transaction_data") or {}
        if not dados.get("qr_code"):
            raise ErroPagamento("O Mercado Pago não devolveu o código Pix.")
        return Cobranca(str(r["id"]), _STATUS_MP.get(r.get("status"), PENDENTE),
                        dados["qr_code"], dados.get("qr_code_base64"), expira.isoformat())

    def consultar(self, externo_id: str) -> str:
        r = self._req("GET", f"/v1/payments/{int(externo_id)}")
        return _STATUS_MP.get(r.get("status"), PENDENTE)

    def reembolsar(self, externo_id: str) -> None:
        """Devolve o valor total do pagamento."""
        self._req("POST", f"/v1/payments/{int(externo_id)}/refunds", {}, chave=f"tuvai-reembolso-{externo_id}")


def criar_provedor(config: dict):
    if config.get("MP_ACCESS_TOKEN"):
        return ProvedorMercadoPago(config["MP_ACCESS_TOKEN"])
    return ProvedorSimulado()
