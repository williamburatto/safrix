"""Carteira de expansão: quais projetos fazer, em que ano, com o dinheiro disponível.

Recebe uma lista de projetos (usinas, polos, outros países) com
investimento, VPL, país e o primeiro ano possível (por exemplo, quando a
regra do país estiver pronta). Escolhe, por programação linear inteira, o
conjunto e o ano de início que maximizam o VPL total, respeitando:
- o orçamento de cada ano (o investimento se espalha entre o ano de
  início e o seguinte);
- um teto por país, como fração do orçamento total (para diversificar o
  risco sem obrigar a carteira a incluir projetos ruins).
Projetos com VPL negativo ficam fora, salvo pedido explícito.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import lil_matrix


def otimizar_carteira(projetos: pd.DataFrame, orcamento_ano: list[float], taxa: float = 0.12,
                      fracao_ano1: float = 0.6, teto_pais: float | None = None,
                      incluir_vpl_negativo: bool = False, tempo_limite: float = 60.0) -> dict:
    """projetos: id, pais, capex, vpl, ano_min (0 = primeiro ano)."""
    H = len(orcamento_ano)
    P = len(projetos)
    var = [(p, t) for p in range(P) for t in range(int(projetos.iloc[p]["ano_min"]), H)
           if incluir_vpl_negativo or projetos.iloc[p]["vpl"] > 0]
    N = len(var)
    if N == 0:
        return {"status": "sem projetos elegíveis no horizonte", "plano": pd.DataFrame()}
    capex = projetos["capex"].to_numpy(float)
    vpl = projetos["vpl"].to_numpy(float)
    c = np.array([-vpl[p] / (1 + taxa) ** t for p, t in var])
    paises = sorted(projetos["pais"].unique())
    nlin = P + H + (len(paises) if teto_pais is not None else 0)
    A = lil_matrix((nlin, N)); lb, ub = [], []
    for p in range(P):
        for n, (pp, t) in enumerate(var):
            if pp == p:
                A[p, n] = 1
        lb.append(0); ub.append(1)
    for h in range(H):
        for n, (p, t) in enumerate(var):
            if t == h:
                A[P + h, n] += capex[p] * (fracao_ano1 if t + 1 < H else 1.0)
            elif t + 1 == h:
                A[P + h, n] += capex[p] * (1 - fracao_ano1)
        lb.append(0); ub.append(orcamento_ano[h])
    if teto_pais is not None:
        total = float(sum(orcamento_ano))
        for k, pais in enumerate(paises):
            for n, (p, t) in enumerate(var):
                if projetos.iloc[p]["pais"] == pais:
                    A[P + H + k, n] = capex[p]
            lb.append(0); ub.append(teto_pais * total)
    res = milp(c, constraints=LinearConstraint(A.tocsr(), lb, ub), integrality=np.ones(N), bounds=Bounds(0, 1),
               options={"time_limit": tempo_limite})
    if res.x is None:
        return {"status": "sem solução", "mensagem": res.message, "plano": pd.DataFrame()}
    x = np.round(res.x).astype(int)
    linhas = []
    for n, (p, t) in enumerate(var):
        if x[n]:
            r = projetos.iloc[p]
            linhas.append({"id": r["id"], "pais": r["pais"], "ano_inicio": t + 1, "capex": capex[p], "vpl": vpl[p],
                           "vpl_descontado": vpl[p] / (1 + taxa) ** t})
    plano = pd.DataFrame(linhas, columns=["id", "pais", "ano_inicio", "capex", "vpl", "vpl_descontado"]).sort_values(["ano_inicio", "id"])
    uso = []
    for h in range(H):
        gasto = sum(capex[p] * (fracao_ano1 if t + 1 < H else 1.0) for n, (p, t) in enumerate(var) if x[n] and t == h) \
            + sum(capex[p] * (1 - fracao_ano1) for n, (p, t) in enumerate(var) if x[n] and t + 1 == h)
        uso.append({"ano": h + 1, "orcamento": orcamento_ano[h], "investido": gasto})
    fora = projetos[~projetos["id"].isin(plano["id"])].copy()
    fora["motivo"] = np.where(fora["vpl"] <= 0, "VPL negativo nas premissas atuais",
                              np.where(fora["ano_min"] >= H, "fora do horizonte", "orçamento ou teto por país"))
    return {"status": "otimo" if res.status == 0 else "limite de tempo", "plano": plano.reset_index(drop=True),
            "uso_orcamento": pd.DataFrame(uso), "fora": fora[["id", "pais", "capex", "vpl", "motivo"]].reset_index(drop=True),
            "vpl_total": float(-res.fun)}


def montar_projetos(plano_expansao: pd.DataFrame | None = None, resultado_polos: dict | None = None,
                    comparacao_paises: pd.DataFrame | None = None, ano_min_pais: dict | None = None) -> pd.DataFrame:
    """Junta as saídas dos outros módulos numa lista única de projetos.

    ano_min_pais: primeiro ano possível por país (0 = já), por exemplo quando
    a regra do biometano estiver pronta. Padrão: Brasil 0, Colômbia 1,
    Chile 2, demais 3.
    """
    ano_min_pais = ano_min_pais or {"BR": 0, "CO": 1, "CL": 2, "MX": 3, "AR": 3, "PE": 3}
    linhas = []
    if plano_expansao is not None:
        for _, r in plano_expansao.iterrows():
            if pd.notna(r["vpl_hoje"]) and pd.notna(r["capex_hoje"]):
                linhas.append({"id": r["nome"], "pais": "BR", "capex": r["capex_hoje"], "vpl": r["vpl_hoje"], "ano_min": 0})
    if resultado_polos is not None and resultado_polos.get("status") in ("otimo", "limite de tempo"):
        linhas.append({"id": f"Polos ({len(resultado_polos['polos'])} centrais)", "pais": "BR",
                       "capex": resultado_polos["capex_total"], "vpl": resultado_polos["vpl_sistema"], "ano_min": 0})
    if comparacao_paises is not None:
        for _, r in comparacao_paises.iterrows():
            if r["pais"] == "BR":
                continue
            linhas.append({"id": f"Planta de referência ({r['nome']})", "pais": r["pais"], "capex": r["capex_brl"],
                           "vpl": r["vpl_brl"], "ano_min": ano_min_pais.get(r["pais"], 3)})
    return pd.DataFrame(linhas, columns=["id", "pais", "capex", "vpl", "ano_min"])
