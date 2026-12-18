"""Medição assinada e ACV dinâmica.

Cada medidor (vazão de biometano, energia, diesel da frota, cana moída)
assina suas leituras com Ed25519 e encadeia cada leitura ao hash da
anterior. Assim o Safrix, a certificadora e o banco podem verificar, sem
confiar na usina nem no Safrix:

* que a leitura veio daquele medidor (assinatura);
* que nada foi alterado, apagado ou inserido depois (cadeia de hashes);
* onde há lacunas de tempo (medidor parado).

Com leituras verificadas, a intensidade de carbono (gCO2e/MJ) deixa de ser
um número anual da certificação e passa a ser calculada por período, com o
que de fato aconteceu: quanta energia fóssil entrou, quanto metano escapou,
quanto biometano substituiu diesel. É a "ACV dinâmica".

Fatores de emissão: valores de referência para demonstração; a versão de
produção usa os fatores da RenovaCalc vigente.
"""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass, field

import pandas as pd
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

GENESIS = "0" * 64


def _canon(d: dict) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


@dataclass
class Medidor:
    id: str
    grandeza: str          # biometano_nm3, eletricidade_kwh, diesel_l, cana_t, metano_escape_nm3
    chave: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate, repr=False)
    ultimo_hash: str = GENESIS
    seq: int = 0

    @property
    def chave_publica_b64(self) -> str:
        raw = self.chave.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return base64.b64encode(raw).decode()

    def ler(self, instante: str, valor: float) -> dict:
        corpo = {"medidor": self.id, "grandeza": self.grandeza, "seq": self.seq, "instante": instante,
                 "valor": round(float(valor), 6), "anterior": self.ultimo_hash}
        h = hashlib.sha256(_canon(corpo)).hexdigest()
        leitura = {**corpo, "hash": h, "assinatura": base64.b64encode(self.chave.sign(h.encode())).decode()}
        self.ultimo_hash, self.seq = h, self.seq + 1
        return leitura


def verificar(leituras: list[dict], chaves_publicas: dict[str, str], passo_horas: float | None = None) -> dict:
    """Verifica assinatura, cadeia e lacunas, por medidor. Devolve válidas e problemas."""
    problemas, validas = [], []
    por_medidor: dict[str, list[dict]] = {}
    for l in leituras:
        por_medidor.setdefault(l["medidor"], []).append(l)
    for mid, ls in por_medidor.items():
        if mid not in chaves_publicas:
            problemas.append({"medidor": mid, "seq": None, "tipo": "medidor_desconhecido"})
            continue
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(chaves_publicas[mid]))
        anterior, seq_esperada, t_ant = GENESIS, 0, None
        for l in sorted(ls, key=lambda x: x["seq"]):
            corpo = {k: l[k] for k in ("medidor", "grandeza", "seq", "instante", "valor", "anterior")}
            h = hashlib.sha256(_canon(corpo)).hexdigest()
            ok = True
            if h != l["hash"]:
                problemas.append({"medidor": mid, "seq": l["seq"], "tipo": "conteudo_alterado"}); ok = False
            else:
                try:
                    pub.verify(base64.b64decode(l["assinatura"]), h.encode())
                except InvalidSignature:
                    problemas.append({"medidor": mid, "seq": l["seq"], "tipo": "assinatura_invalida"}); ok = False
            if l["seq"] != seq_esperada:
                problemas.append({"medidor": mid, "seq": l["seq"], "tipo": "leitura_faltando", "esperada": seq_esperada})
            elif l["anterior"] != anterior:
                problemas.append({"medidor": mid, "seq": l["seq"], "tipo": "cadeia_quebrada"}); ok = False
            t = pd.Timestamp(l["instante"])
            if passo_horas and t_ant is not None and (t - t_ant) / pd.Timedelta(hours=1) > 1.5 * passo_horas:
                problemas.append({"medidor": mid, "seq": l["seq"], "tipo": "lacuna_de_tempo",
                                  "horas": float((t - t_ant) / pd.Timedelta(hours=1))})
            anterior, seq_esperada, t_ant = l["hash"], l["seq"] + 1, t
            if ok:
                validas.append(l)
    return {"validas": validas, "problemas": problemas, "integra": not problemas,
            "n_total": len(leituras), "n_validas": len(validas)}


# ---------------------------------------------------------------------------
# ACV dinâmica
# ---------------------------------------------------------------------------
FATORES_ACV = {
    # Oficiais (Resolução CNPE nº 4/2026, programa de biometano da Lei do Combustível do Futuro)
    "gnv_gco2e_por_mj": 76.85,            # gás natural veicular fóssil
    "biometano_ref_gco2e_por_mj": 8.55,   # intensidade de referência do biometano
    # Referências típicas; em produção, os da RenovaCalc vigente
    "diesel_gco2e_por_mj": 86.5,          # diesel fóssil, comparador para uso em frota
    "eletricidade_rede_gco2e_por_kwh": 60.0,
    "diesel_consumido_gco2e_por_l": 3200.0,
    "metano_gwp100": 28.0,
    "kg_por_nm3_ch4": 0.716,
    "mj_por_nm3_biometano": 35.9,
    "cultivo_transporte_gco2e_por_t_cana": 25_000.0,  # alocação simplificada ao biometano
    "alocacao_biometano": 0.01,        # vinhaça é resíduo: carga pequena
}


def intensidade_carbono(df: pd.DataFrame, fatores: dict | None = None) -> pd.DataFrame:
    """Intensidade de carbono do biometano por período.

    df: uma linha por período com biometano_nm3, eletricidade_kwh, diesel_l, cana_t, metano_escape_nm3.
    """
    f = {**FATORES_ACV, **(fatores or {})}
    out = df.copy()
    mj = out["biometano_nm3"] * f["mj_por_nm3_biometano"]
    emis = (out["eletricidade_kwh"] * f["eletricidade_rede_gco2e_por_kwh"]
            + out["diesel_l"] * f["diesel_consumido_gco2e_por_l"]
            + out["metano_escape_nm3"] * f["kg_por_nm3_ch4"] * 1000 * f["metano_gwp100"]
            + out["cana_t"] * f["cultivo_transporte_gco2e_por_t_cana"] * f["alocacao_biometano"])
    out["ic_gco2e_mj"] = emis / mj.where(mj > 0)
    out["reducao_vs_diesel"] = 1 - out["ic_gco2e_mj"] / f["diesel_gco2e_por_mj"]
    out["reducao_vs_gnv"] = 1 - out["ic_gco2e_mj"] / f["gnv_gco2e_por_mj"]
    out["acima_da_referencia"] = out["ic_gco2e_mj"] > f["biometano_ref_gco2e_por_mj"]
    out["tco2e_evitadas"] = (f["diesel_gco2e_por_mj"] * mj - emis) / 1e6
    return out


def agregar_leituras(validas: list[dict], freq: str = "W") -> pd.DataFrame:
    """Soma as leituras válidas por grandeza e período."""
    if not validas:
        return pd.DataFrame()
    df = pd.DataFrame(validas)
    df["instante"] = pd.to_datetime(df["instante"])
    tab = df.pivot_table(index=pd.Grouper(key="instante", freq=freq), columns="grandeza", values="valor", aggfunc="sum")
    for g in ("biometano_nm3", "eletricidade_kwh", "diesel_l", "cana_t", "metano_escape_nm3"):
        if g not in tab:
            tab[g] = 0.0
    return tab.fillna(0.0)


def demo(dias: int = 56, seed: int = 3) -> tuple[list[dict], dict[str, str]]:
    """Cinco medidores diários; na semana 6 o escape de metano sobe (vazamento)."""
    import numpy as np
    rng = np.random.default_rng(seed)
    meds = {g: Medidor(f"MED-{i + 1:02d}", g) for i, g in enumerate(
        ["biometano_nm3", "eletricidade_kwh", "diesel_l", "cana_t", "metano_escape_nm3"])}
    base = {"biometano_nm3": 6500, "eletricidade_kwh": 2600, "diesel_l": 180, "cana_t": 9000, "metano_escape_nm3": 65}
    leituras = []
    for d in range(dias):
        t = (pd.Timestamp("2026-08-03") + pd.Timedelta(days=d)).isoformat()
        for g, m in meds.items():
            v = base[g] * (1 + rng.normal(0, 0.04))
            if g == "metano_escape_nm3" and 35 <= d < 42:
                v *= 4.0
            leituras.append(m.ler(t, v))
    return leituras, {m.id: m.chave_publica_b64 for m in meds.values()}
