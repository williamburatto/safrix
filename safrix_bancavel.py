"""Dossiê bancável: risco de pagamento da dívida de uma planta.

Simula preços e produção ano a ano e calcula o índice de cobertura do
serviço da dívida (ICSD, em inglês DSCR): caixa disponível dividido pela
parcela. Bancos costumam pedir ICSD mínimo entre 1,2 e 1,4.

Saídas: ICSD mediano e no cenário ruim (P10), chance de algum ano ficar
abaixo de 1,0, e a dívida máxima que mantém o ICSD do cenário ruim acima
da meta.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Projeto:
    nome: str = "Projeto de demonstração"
    capex: float = 140e6
    nm3_dia: float = 45_000.0
    dias_ano: float = 330.0
    preco_biometano: float = 3.10       # R$/Nm3 líquido de custos de rota
    custo_variavel: float = 0.85        # R$/Nm3 (biodigestão + purificação + rota)
    opex_fixo: float = 4.2e6            # R$/ano (3% do capex)
    cgob: float = 60.0                  # R$/certificado
    vender_cgob: bool = True
    anos: int = 15
    # Incertezas (desvio-padrão anual dos log-preços e da disponibilidade)
    vol_biometano: float = 0.10
    vol_cgob: float = 0.35
    disponibilidade_media: float = 0.92
    disponibilidade_dp: float = 0.05
    rampa_anos: int = 1                 # primeiro ano com 70% da produção


@dataclass
class Divida:
    fracao: float = 0.60
    taxa: float = 0.11
    prazo: int = 10
    carencia: int = 1
    moeda: str = "local"          # "local" ou "USD" (dívida em dólar com receita em moeda local)
    vol_cambio: float = 0.12      # desvio-padrão anual do câmbio (dívida em dólar)


def parcelas(principal: float, d: Divida, anos: int) -> np.ndarray:
    """Sistema de amortização constante (SAC) após a carência; juros na carência."""
    p = np.zeros(anos)
    saldo = principal
    n_amort = d.prazo - d.carencia
    amort = principal / n_amort if n_amort > 0 else principal
    for t in range(min(d.prazo, anos)):
        juros = saldo * d.taxa
        if t < d.carencia:
            p[t] = juros
        else:
            p[t] = juros + amort
            saldo -= amort
    return p


def _ar1_lognormal(rng, n: int, t: int, vol: float, phi: float = 0.7) -> np.ndarray:
    """Fator de preço com reversão à média: x_t = phi x_{t-1} + vol e_t.

    A variância de longo prazo de x é vol^2 / (1 - phi^2); a média do fator
    é 1 em todos os anos (correção de Jensen).
    """
    x = np.zeros((n, t))
    e = rng.standard_normal((n, t)) * vol
    x[:, 0] = e[:, 0]
    for k in range(1, t):
        x[:, k] = phi * x[:, k - 1] + e[:, k]
    var = np.array([vol ** 2 * sum(phi ** (2 * j) for j in range(k + 1)) for k in range(t)])
    return np.exp(x - 0.5 * var)


def simular_caixa(pj: Projeto, n: int = 3000, seed: int = 11) -> np.ndarray:
    """Caixa disponível para a dívida (CFADS), matriz n x anos."""
    rng = np.random.default_rng(seed)
    t = pj.anos
    preco = pj.preco_biometano * _ar1_lognormal(rng, n, t, pj.vol_biometano)
    cgob = pj.cgob * _ar1_lognormal(rng, n, t, pj.vol_cgob)
    disp = np.clip(rng.normal(pj.disponibilidade_media, pj.disponibilidade_dp, (n, t)), 0.5, 0.99)
    rampa = np.ones(t)
    rampa[:pj.rampa_anos] = 0.70
    vol = pj.nm3_dia * pj.dias_ano * disp * rampa
    receita = vol * (preco - pj.custo_variavel) + (vol / 100.0 * cgob if pj.vender_cgob else 0.0)
    return receita - pj.opex_fixo


def fator_cambio(d: Divida, n: int, anos: int, seed: int = 23) -> np.ndarray:
    """Variação do câmbio em relação a hoje (1 = mesmo câmbio), matriz n x anos.

    Passeio aleatório lognormal sem tendência: a média do fator fica em 1,
    mas a dispersão cresce com o tempo, que é o risco de quem deve em dólar.
    """
    if d.moeda.upper() != "USD":
        return np.ones((n, anos))
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((n, anos)).cumsum(axis=1) * d.vol_cambio
    var = d.vol_cambio ** 2 * np.arange(1, anos + 1)
    return np.exp(z - 0.5 * var)


def analisar(pj: Projeto, d: Divida | None = None, meta_icsd: float = 1.30, n: int = 3000,
             seed: int = 11) -> dict:
    d = d or Divida()
    caixa = simular_caixa(pj, n=n, seed=seed)
    fx = fator_cambio(d, n, pj.anos)
    principal = pj.capex * d.fracao
    serv = parcelas(principal, d, pj.anos)
    anos_div = serv > 0
    serv_mat = serv[anos_div] * fx[:, anos_div]
    icsd = caixa[:, anos_div] / serv_mat
    icsd_min = icsd.min(axis=1)
    divida_max = divida_maxima(caixa, d, pj, meta_icsd, fx)
    return {
        "principal": principal,
        "icsd_medio_p50": float(np.median(icsd.mean(axis=1))),
        "icsd_minimo_p50": float(np.median(icsd_min)),
        "icsd_minimo_p10": float(np.percentile(icsd_min, 10)),
        "prob_icsd_abaixo_1": float((icsd_min < 1.0).mean()),
        "prob_icsd_abaixo_meta": float((icsd_min < meta_icsd).mean()),
        "divida_maxima_p10": divida_max,
        "fracao_divida_maxima": divida_max / pj.capex,
        "caixa_p50_ano": np.median(caixa, axis=0),
        "caixa_p10_ano": np.percentile(caixa, 10, axis=0),
        "servico_divida": serv,
        "icsd_min_amostras": icsd_min,
    }


def divida_maxima(caixa: np.ndarray, d: Divida, pj: Projeto, meta: float, fx: np.ndarray | None = None) -> float:
    """Maior principal em que o ICSD mínimo do cenário P10 fica >= meta."""
    fx = fx if fx is not None else np.ones_like(caixa)
    lo, hi = 0.0, pj.capex * 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        serv = parcelas(mid, d, pj.anos)
        m = serv > 0
        if mid == 0 or not m.any():
            lo = mid; continue
        p10 = np.percentile((caixa[:, m] / (serv[m] * fx[:, m])).min(axis=1), 10)
        if p10 >= meta:
            lo = mid
        else:
            hi = mid
    return lo


def comparar_moeda_divida(pj: Projeto, d_local: Divida | None = None, d_usd: Divida | None = None,
                          meta_icsd: float = 1.30) -> pd.DataFrame:
    """Dívida em moeda local (juro maior) contra dívida em dólar (juro menor, risco cambial)."""
    d_local = d_local or Divida()
    d_usd = d_usd or Divida(taxa=0.075, moeda="USD")
    linhas = []
    for nome, d in [("Moeda local", d_local), ("Dólar", d_usd)]:
        r = analisar(pj, d, meta_icsd)
        linhas.append({"divida": nome, "juro": d.taxa, "icsd_min_p50": r["icsd_minimo_p50"],
                       "icsd_min_p10": r["icsd_minimo_p10"], "prob_abaixo_1": r["prob_icsd_abaixo_1"],
                       "divida_maxima": r["divida_maxima_p10"]})
    return pd.DataFrame(linhas)


def efeito_do_cgob(pj: Projeto, d: Divida | None = None, meta_icsd: float = 1.30) -> dict:
    """Quanto o CGOB aumenta a capacidade de financiamento."""
    com = analisar(pj, d, meta_icsd)
    pj2 = Projeto(**{**pj.__dict__, "vender_cgob": False})
    sem = analisar(pj2, d, meta_icsd)
    return {"divida_com_cgob": com["divida_maxima_p10"], "divida_sem_cgob": sem["divida_maxima_p10"],
            "acrescimo": com["divida_maxima_p10"] - sem["divida_maxima_p10"]}
