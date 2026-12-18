"""Análise de sensibilidade de um projeto de nova planta (gráfico de tornado).

Varia cada premissa para cima e para baixo, mantendo as outras, e mede o
efeito no VPL da melhor rota liberada. Mostra ao banco e ao investidor
quais premissas mais pesam no resultado.
"""
from __future__ import annotations

from dataclasses import replace

import pandas as pd

from safrix_parametros import Precos, Custos
from safrix_expansao import PremissasExpansao, planejar
from safrix_regulatorio import carregar_regras

VARIAVEIS = [
    ("precos", "biometano_injecao", "Preço do biometano (gasoduto)"),
    ("precos", "biometano_distribuidora", "Preço do biometano (distribuidora)"),
    ("precos", "biometano_gnc", "Preço do biometano (GNC)"),
    ("precos", "diesel_l", "Preço do diesel evitado"),
    ("precos", "cgob", "Preço do CGOB"),
    ("custos", "upgrading", "Custo de purificação"),
    ("premissas", "capex_ref_rs", "Investimento da planta"),
    ("premissas", "custo_biodigestao", "Custo de operação do biodigestor"),
    ("premissas", "taxa", "Taxa de desconto"),
    ("premissas", "dias_ano", "Dias de operação por ano"),
]


def tornado(candidato: pd.Series, precos: Precos | None = None, custos: Custos | None = None,
            premissas: PremissasExpansao | None = None, variacao: float = 0.20, regras=None) -> pd.DataFrame:
    precos, custos = precos or Precos(), custos or Custos()
    premissas = premissas or PremissasExpansao()
    if regras is None:
        regras, _ = carregar_regras()
    df1 = pd.DataFrame([candidato])
    base = planejar(df1, precos, custos, premissas, regras).iloc[0]["vpl_hoje"]
    linhas = []
    for grupo, campo, nome in VARIAVEIS:
        vals = {}
        for sinal in (-1, 1):
            p, k, pr = precos, custos, premissas
            if grupo == "precos":
                p = replace(precos, **{campo: getattr(precos, campo) * (1 + sinal * variacao)})
            elif grupo == "custos":
                k = replace(custos, **{campo: getattr(custos, campo) * (1 + sinal * variacao)})
            else:
                pr = replace(premissas, **{campo: getattr(premissas, campo) * (1 + sinal * variacao)})
            vals[sinal] = planejar(df1, p, k, pr, regras).iloc[0]["vpl_hoje"]
        linhas.append({"premissa": nome, "vpl_baixo": vals[-1], "vpl_alto": vals[1],
                       "amplitude": abs(vals[1] - vals[-1])})
    out = pd.DataFrame(linhas).sort_values("amplitude", ascending=False).reset_index(drop=True)
    out.attrs["vpl_base"] = base
    out.attrs["variacao"] = variacao
    return out
