"""Polos de biometano: agregar produtores pequenos em centrais de purificação.

Uma granja pequena não paga sozinha uma planta de purificação. O polo
recebe o biogás de várias granjas (por caminhão de biogás comprimido),
purifica, vende o biometano e paga cada produtor por Nm3 entregue.

O módulo decide, por programação linear inteira (MILP):
- onde abrir polos e de que tamanho;
- quais produtores ligar a cada polo (ou deixar de fora, se não compensa);
- quanto o sistema rende e quanto os produtores recebem.

É o mesmo problema da usina virtual de biogás, agora com a escolha dos
locais. Serve tanto para o oeste catarinense quanto para outro país,
porque o preço do gás e dos créditos vem do perfil do país.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import lil_matrix

from safrix_geo import km_estrada
from safrix_paises import carregar_paises, preco_gas_brl_por_nm3, receita_atributos_brl_por_nm3


@dataclass
class PremissasPolo:
    portes_nm3_dia: list = field(default_factory=lambda: [5_000.0, 15_000.0, 40_000.0])
    capex_ref_rs: float = 35e6           # purificação + compressão + conexão para 20 mil Nm3/dia (hipótese)
    capex_ref_nm3_dia: float = 20_000.0
    expoente_escala: float = 0.7
    opex_fixo_frac: float = 0.04
    custo_purificacao_nm3: float = 0.35
    frete_nm3_km: float = 0.006          # biogás comprimido por caminhão (hipótese)
    capex_por_produtor: float = 250_000.0  # compressão e armazenagem na granja
    pagamento_produtor_nm3: float = 0.80   # R$ por Nm3 de metano entregue (renda do produtor)
    km_max: float = 60.0
    dias_ano: float = 330.0
    taxa: float = 0.12
    anos: int = 15
    sinuosidade: float = 1.3

    @property
    def crf(self) -> float:
        r, n = self.taxa, self.anos
        return r * (1 + r) ** n / ((1 + r) ** n - 1)


def otimizar_polos(produtores: pd.DataFrame, locais: pd.DataFrame, pais: str = "BR",
                   premissas: PremissasPolo | None = None, dados_paises: dict | None = None,
                   tempo_limite: float = 60.0) -> dict:
    """produtores: nome, lat, lon, nm3_dia, substrato. locais: nome, lat, lon."""
    pr = premissas or PremissasPolo()
    dp = dados_paises or carregar_paises()
    gas = preco_gas_brl_por_nm3(pais, dp)
    I, J, K = len(produtores), len(locais), len(pr.portes_nm3_dia)
    dist = np.array([[km_estrada(a.lat, a.lon, b.lat, b.lon, pr.sinuosidade) for b in locais.itertuples()]
                     for a in produtores.itertuples()])
    pares = [(i, j) for i in range(I) for j in range(J) if dist[i, j] <= pr.km_max]
    nx = len(pares)
    ny = J * K
    N = nx + ny
    c = np.zeros(N)
    vol_ano = produtores["nm3_dia"].to_numpy() * pr.dias_ano
    margem_ij = {}
    for n, (i, j) in enumerate(pares):
        atr = receita_atributos_brl_por_nm3(pais, produtores.iloc[i]["substrato"], dp)["total"]
        m = gas + atr - pr.custo_purificacao_nm3 - pr.pagamento_produtor_nm3 - pr.frete_nm3_km * dist[i, j]
        margem_ij[(i, j)] = m
        c[n] = -(vol_ano[i] * m - pr.capex_por_produtor * pr.crf)
    custo_porte = []
    for k, cap in enumerate(pr.portes_nm3_dia):
        capex = pr.capex_ref_rs * (cap / pr.capex_ref_nm3_dia) ** pr.expoente_escala
        custo_porte.append((capex, capex * pr.crf + pr.opex_fixo_frac * capex))
    for j in range(J):
        for k in range(K):
            c[nx + j * K + k] = custo_porte[k][1]

    A = lil_matrix((I + J + J, N))
    lb, ub = [], []
    linha = 0
    for i in range(I):  # cada produtor em no máximo um polo
        for n, (ii, j) in enumerate(pares):
            if ii == i:
                A[linha, n] = 1
        lb.append(0); ub.append(1); linha += 1
    for j in range(J):  # capacidade do polo
        for n, (i, jj) in enumerate(pares):
            if jj == j:
                A[linha, n] = produtores.iloc[i]["nm3_dia"]
        for k, cap in enumerate(pr.portes_nm3_dia):
            A[linha, nx + j * K + k] = -cap
        lb.append(-np.inf); ub.append(0); linha += 1
    for j in range(J):  # no máximo um porte por local
        for k in range(K):
            A[linha, nx + j * K + k] = 1
        lb.append(0); ub.append(1); linha += 1
    res = milp(c, constraints=LinearConstraint(A.tocsr(), lb, ub), integrality=np.ones(N),
               bounds=Bounds(0, 1), options={"time_limit": tempo_limite})
    if res.x is None:
        return {"status": "sem solução", "mensagem": res.message}
    x = np.round(res.x).astype(int)
    lig = []
    for n, (i, j) in enumerate(pares):
        if x[n]:
            p = produtores.iloc[i]
            lig.append({"produtor": p["nome"], "polo": locais.iloc[j]["nome"], "km": dist[i, j], "nm3_dia": p["nm3_dia"],
                        "renda_produtor_ano": vol_ano[i] * pr.pagamento_produtor_nm3,
                        "margem_polo_nm3": margem_ij[(i, j)]})
    ligacoes = pd.DataFrame(lig, columns=["produtor", "polo", "km", "nm3_dia", "renda_produtor_ano", "margem_polo_nm3"])
    polos = []
    for j in range(J):
        for k in range(K):
            if x[nx + j * K + k]:
                usado = ligacoes.loc[ligacoes["polo"] == locais.iloc[j]["nome"], "nm3_dia"].sum()
                polos.append({"polo": locais.iloc[j]["nome"], "lat": locais.iloc[j]["lat"], "lon": locais.iloc[j]["lon"],
                              "porte_nm3_dia": pr.portes_nm3_dia[k], "uso_nm3_dia": usado,
                              "ocupacao": usado / pr.portes_nm3_dia[k], "capex": custo_porte[k][0],
                              "produtores": int((ligacoes["polo"] == locais.iloc[j]["nome"]).sum())})
    polos = pd.DataFrame(polos)
    resultado_ano = float(-res.fun)
    fator = (1 - (1 + pr.taxa) ** -pr.anos) / pr.taxa
    capex_total = (polos["capex"].sum() if len(polos) else 0.0) + len(ligacoes) * pr.capex_por_produtor
    return {"status": "otimo" if res.status == 0 else "limite de tempo",
            "polos": polos, "ligacoes": ligacoes,
            "produtores_atendidos": len(ligacoes), "produtores_total": I,
            "nm3_dia_atendido": float(ligacoes["nm3_dia"].sum()) if len(ligacoes) else 0.0,
            "renda_produtores_ano": float(ligacoes["renda_produtor_ano"].sum()) if len(ligacoes) else 0.0,
            "resultado_anual_equivalente": resultado_ano,
            "vpl_sistema": resultado_ano * fator,
            "capex_total": capex_total,
            "gas_brl_nm3": gas}


def produtores_demo(n: int = 40, seed: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Granjas e locais de polo FICTÍCIOS no oeste de Santa Catarina."""
    rng = np.random.default_rng(seed)
    centros = [(-27.23, -52.03), (-27.10, -52.62), (-27.00, -51.15), (-26.88, -52.40)]
    linhas = []
    for k in range(n):
        lat0, lon0 = centros[k % len(centros)]
        linhas.append({"nome": f"Granja {k + 1:02d}", "lat": lat0 + rng.normal(0, 0.12), "lon": lon0 + rng.normal(0, 0.15),
                       "nm3_dia": float(np.round(rng.lognormal(np.log(900), 0.6), -1)),
                       "substrato": "dejeto suíno" if rng.random() < 0.75 else "dejeto suíno e aves"})
    locais = pd.DataFrame([
        {"nome": "Polo Concórdia", "lat": -27.23, "lon": -52.03},
        {"nome": "Polo Chapecó", "lat": -27.10, "lon": -52.62},
        {"nome": "Polo Seara", "lat": -27.15, "lon": -52.31},
        {"nome": "Polo Videira", "lat": -27.00, "lon": -51.15},
        {"nome": "Polo Xanxerê", "lat": -26.88, "lon": -52.40},
        {"nome": "Polo Joaçaba", "lat": -27.17, "lon": -51.50},
    ])
    return pd.DataFrame(linhas), locais
