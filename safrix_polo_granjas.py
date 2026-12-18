"""Polo de granjas: o que cada produtor ganha e o que falta para o banco aprovar.

Usa a otimização de polos (polos.py) e acrescenta o que o produtor e a
cooperativa precisam ver: ganho mensal por granja, biometano do polo e a
lista, em ordem, do que falta até o pedido de crédito.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from safrix_polos import PremissasPolo, otimizar_polos, produtores_demo

PASSOS_CREDITO = [
    ("contrato_dejetos", "Contrato de fornecimento de dejetos com as granjas", 1),
    ("medidor_granjas", "Medidor assinado em cada granja", 3),
    ("licenca", "Licença ambiental do polo", 5),
    ("garantias", "Seguro e garantias do biodigestor", 6),
    ("pedido_credito", "Pedido de crédito ao banco", 7),
]


@dataclass
class SituacaoPolo:
    contrato_dejetos: bool = True
    medidor_granjas: bool = False
    licenca: bool = False
    garantias: bool = False
    pedido_credito: bool = False


def detalhar_polo(resultado: dict, polo: str | None = None) -> dict:
    """Granjas de um polo com o ganho mensal de cada uma. Sem `polo`, pega o de maior volume."""
    lig = resultado["ligacoes"]
    if lig.empty:
        return {"polo": None, "granjas": lig, "nm3_dia": 0.0, "ganho_medio_mes": 0.0}
    if polo is None:
        polo = lig.groupby("polo")["nm3_dia"].sum().idxmax()
    g = lig[lig["polo"] == polo].copy()
    g["ganho_mes"] = g["renda_produtor_ano"] / 12
    g = g.sort_values("nm3_dia", ascending=False)
    return {"polo": polo, "granjas": g[["produtor", "km", "nm3_dia", "ganho_mes"]].reset_index(drop=True),
            "nm3_dia": float(g["nm3_dia"].sum()), "ganho_medio_mes": float(g["ganho_mes"].mean()),
            "n_granjas": len(g)}


def plano_ate_credito(s: SituacaoPolo) -> pd.DataFrame:
    """Passos em ordem com situação e mês previsto; o primeiro não feito é o próximo."""
    linhas, proximo = [], None
    for chave, texto, mes in PASSOS_CREDITO:
        feito = getattr(s, chave)
        if not feito and proximo is None:
            proximo = chave
        linhas.append({"passo": texto, "situacao": "feito" if feito else ("próximo" if chave == proximo else "a fazer"),
                       "mes": mes})
    return pd.DataFrame(linhas)


def prontidao_polo(s: SituacaoPolo) -> dict:
    feitos = sum(getattr(s, c) for c, _, _ in PASSOS_CREDITO[:-1])
    total = len(PASSOS_CREDITO) - 1
    faltam = [t for c, t, _ in PASSOS_CREDITO[:-1] if not getattr(s, c)]
    return {"nota": round(100 * feitos / total), "faltam": faltam, "pronto": not faltam}


def demo(n_granjas: int = 40, seed: int = 5, premissas: PremissasPolo | None = None) -> dict:
    prod, locais = produtores_demo(n_granjas, seed)
    res = otimizar_polos(prod, locais, premissas=premissas, tempo_limite=30)
    det = detalhar_polo(res)
    pos = prod.set_index("nome")[["lat", "lon"]]
    det["mapa"] = pos.loc[det["granjas"]["produtor"]].reset_index() if det["polo"] else pd.DataFrame()
    pl = res["polos"]
    det["mapa_polo"] = pl[pl["polo"] == det["polo"]][["polo", "lat", "lon"]] if det["polo"] else pd.DataFrame()
    return {"otimizacao": res, "polo": det}
