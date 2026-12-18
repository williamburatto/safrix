"""Pacote do credor: relatório de lastro que o banco confere sozinho.

O pacote junta, num JSON assinado pela empresa:
- o resumo da medição assinada (quantas leituras, se a cadeia está íntegra,
  e a "raiz": o hash da última leitura de cada medidor);
- o lastro e o teste estatístico do lastro;
- a intensidade de carbono;
- a nota de prontidão para crédito, com o que falta.

O credor recebe o pacote e, se quiser, as leituras. `verificar_pacote`
confere a assinatura do pacote e, com as leituras, refaz a verificação da
medição e compara a raiz: se alguém alterou um número depois, aparece.
"""
from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from safrix import __version__
from safrix_medicao import verificar

PESOS = {  # pontos da nota de prontidão (somam 100); hipótese a validar com credores
    "medicao_integra": 25, "cobertura_dados": 15, "lastro_testado": 20,
    "historico_safras": 15, "carbono_ok": 10, "regras_em_dia": 15,
}
TEXTOS_FALTA = {
    "medicao_integra": "Resolver os problemas da medição (leituras faltando ou alteradas)",
    "cobertura_dados": "Chegar a 98% das leituras válidas no período",
    "lastro_testado": "Passar no teste estatístico do lastro",
    "historico_safras": "Juntar pelo menos 3 safras de histórico",
    "carbono_ok": "Ficar abaixo da intensidade de carbono de referência",
    "regras_em_dia": "Pôr em dia as obrigações regulatórias",
}


def _canon(d: dict) -> bytes:
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def raiz_medicao(leituras: list[dict]) -> str:
    """Hash das últimas leituras de cada medidor, em ordem de medidor."""
    ult: dict[str, dict] = {}
    for l in leituras:
        if l["medidor"] not in ult or l["seq"] > ult[l["medidor"]]["seq"]:
            ult[l["medidor"]] = l
    return hashlib.sha256("".join(ult[k]["hash"] for k in sorted(ult)).encode()).hexdigest()


def nota_prontidao(checagens: dict[str, bool]) -> dict:
    nota = sum(p for k, p in PESOS.items() if checagens.get(k))
    faltam = [TEXTOS_FALTA[k] for k in PESOS if not checagens.get(k)]
    return {"nota": nota, "faltam": faltam, "pesos": PESOS}


def montar_pacote(usina: str, leituras: list[dict], chaves_medidores: dict[str, str], lastro_rs: float,
                  teste_lastro: dict, ic_gco2e_mj: float, ic_referencia: float, safras_historico: int,
                  regras_em_dia: bool, chave_empresa: Ed25519PrivateKey, credor: str = "") -> dict:
    v = verificar(leituras, chaves_medidores)
    cobertura = v["n_validas"] / max(v["n_total"], 1)
    chec = {"medicao_integra": v["integra"], "cobertura_dados": cobertura >= 0.98,
            "lastro_testado": bool(teste_lastro.get("aprovado")), "historico_safras": safras_historico >= 3,
            "carbono_ok": ic_gco2e_mj <= ic_referencia, "regras_em_dia": regras_em_dia}
    instantes = sorted(l["instante"] for l in leituras)
    corpo = {
        "tipo": "pacote_lastro", "versao_safrix": __version__, "usina": usina, "credor": credor,
        "emitido_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "medicao": {"leituras": v["n_total"], "validas": v["n_validas"], "integra": v["integra"],
                    "problemas": len(v["problemas"]), "medidores": sorted(chaves_medidores),
                    "chaves_medidores": chaves_medidores,
                    "de": instantes[0] if instantes else None, "ate": instantes[-1] if instantes else None,
                    "raiz": raiz_medicao(leituras) if leituras else None},
        "lastro": {"valor_rs": round(float(lastro_rs), 2),
                   "teste": {k: teste_lastro.get(k) for k in ("n", "furos", "p_valor", "aprovado")}},
        "carbono": {"ic_gco2e_mj": round(float(ic_gco2e_mj), 2), "referencia_gco2e_mj": ic_referencia},
        "historico_safras": safras_historico, "regras_em_dia": regras_em_dia,
        "checagens": chec, "prontidao": nota_prontidao(chec),
    }
    corpo = json.loads(json.dumps(corpo, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    pub = chave_empresa.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    h = hashlib.sha256(_canon(corpo)).hexdigest()
    return {"corpo": corpo, "hash": h, "assinatura": base64.b64encode(chave_empresa.sign(h.encode())).decode(),
            "chave_publica_empresa": base64.b64encode(pub).decode()}


def verificar_pacote(pacote: dict, leituras: list[dict] | None = None, chave_publica_esperada: str | None = None) -> dict:
    """O que o credor roda: assinatura do pacote e, com as leituras, a medição refeita."""
    problemas = []
    chave = chave_publica_esperada or pacote["chave_publica_empresa"]
    if chave_publica_esperada and chave_publica_esperada != pacote["chave_publica_empresa"]:
        problemas.append("A chave do pacote não é a chave da empresa registrada com o credor.")
    h = hashlib.sha256(_canon(pacote["corpo"])).hexdigest()
    if h != pacote["hash"]:
        problemas.append("O conteúdo do pacote foi alterado depois de assinado.")
    else:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(chave)).verify(base64.b64decode(pacote["assinatura"]), h.encode())
        except InvalidSignature:
            problemas.append("A assinatura do pacote não confere.")
    med = pacote["corpo"]["medicao"]
    if leituras is not None:
        v = verificar(leituras, med["chaves_medidores"])
        if v["n_validas"] != med["validas"] or v["integra"] != med["integra"]:
            problemas.append("A verificação das leituras não bate com o resumo do pacote.")
        if leituras and raiz_medicao(leituras) != med["raiz"]:
            problemas.append("As leituras entregues não são as mesmas que geraram o pacote (raiz diferente).")
    return {"ok": not problemas, "problemas": problemas, "conferiu_leituras": leituras is not None}


def chave_empresa_demo() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"safrix-demo-empresa").digest())
