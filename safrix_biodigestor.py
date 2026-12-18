"""Gêmeo digital do biodigestor de vinhaça (modelo AM2).

O AM2 (Bernard et al., 2001) é o modelo dinâmico de digestão anaeróbia de
duas etapas mais usado para monitoramento e controle: bactérias
acidogênicas (X1) consomem a matéria orgânica (S1, DQO) e produzem ácidos
voláteis (S2); arqueias metanogênicas (X2) consomem os ácidos e produzem
metano. Com ele, o Safrix:

1. calibra os parâmetros mais incertos com as medições da planta;
2. prevê o metano das próximas semanas para uma alimentação planejada
   (inclusive a parada da vinhaça na entressafra);
3. dá uma faixa de previsão e o volume que a planta entrega com 90% de
   chance (P10), que é o que se pode prometer ao banco ou ao comprador;
4. avisa quando a relação ácidos/alcalinidade sobe (risco de acidificação).

Parâmetros padrão: ordem de grandeza da literatura do AM2, a recalibrar com
os dados de cada planta.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.integrate import solve_ivp
from scipy.optimize import least_squares

NM3_POR_MMOL = 22.414e-6


@dataclass
class ParametrosAM2:
    mu1max: float = 1.2      # 1/d
    ks1: float = 7.1         # g DQO/L
    mu2max: float = 0.74     # 1/d
    ks2: float = 9.28        # mmol/L
    ki2: float = 256.0       # (mmol/L)^2  inibição de Haldane
    alfa: float = 0.5        # fração da biomassa que sai com o efluente
    k1: float = 42.14        # g DQO / g X1
    k2: float = 116.5        # mmol AGV / g X1
    k3: float = 268.0        # mmol AGV / g X2
    k6: float = 453.0        # mmol CH4 / g X2


@dataclass
class Planta:
    volume_m3: float = 20_000.0
    s1_entrada: float = 25.0     # g DQO/L da vinhaça
    s2_entrada: float = 80.0     # mmol/L de ácidos voláteis na entrada


def _rhs(t, x, p: ParametrosAM2, D: float, s1in: float, s2in: float):
    X1, X2, S1, S2 = np.maximum(x, 1e-9)
    mu1 = p.mu1max * S1 / (p.ks1 + S1)
    mu2 = p.mu2max * S2 / (p.ks2 + S2 + S2 * S2 / p.ki2)
    return [(mu1 - p.alfa * D) * X1, (mu2 - p.alfa * D) * X2,
            D * (s1in - S1) - p.k1 * mu1 * X1,
            D * (s2in - S2) + p.k2 * mu1 * X1 - p.k3 * mu2 * X2]


def simular(p: ParametrosAM2, planta: Planta, vazao_m3_dia: np.ndarray, s1_entrada: np.ndarray | None = None,
            x0=(0.5, 0.8, 2.0, 5.0)) -> pd.DataFrame:
    """Simula dia a dia. vazao_m3_dia: alimentação diária de vinhaça (0 na entressafra)."""
    n = len(vazao_m3_dia)
    s1e = np.full(n, planta.s1_entrada) if s1_entrada is None else np.asarray(s1_entrada, float)
    x = np.array(x0, dtype=float)
    linhas = []
    for d in range(n):
        D = vazao_m3_dia[d] / planta.volume_m3
        sol = solve_ivp(_rhs, (0, 1), x, args=(p, D, s1e[d], planta.s2_entrada), method="LSODA", rtol=1e-6, atol=1e-8)
        x = np.maximum(sol.y[:, -1], 1e-9)
        X1, X2, S1, S2 = x
        mu2 = p.mu2max * S2 / (p.ks2 + S2 + S2 * S2 / p.ki2)
        q = p.k6 * mu2 * X2                                    # mmol CH4 / L / d
        linhas.append({"dia": d, "vazao_m3": vazao_m3_dia[d], "dqo_saida": S1, "agv": S2,
                       "metano_nm3": q * planta.volume_m3 * 1000 * NM3_POR_MMOL, "X1": X1, "X2": X2})
    return pd.DataFrame(linhas)


PARAMS_CALIBRAVEIS = ("mu1max", "mu2max", "k6")


def calibrar(medicoes: pd.DataFrame, planta: Planta, p0: ParametrosAM2 | None = None,
             nomes=PARAMS_CALIBRAVEIS) -> tuple[ParametrosAM2, dict]:
    """Ajusta parâmetros ao metano medido (colunas: vazao_m3, metano_nm3; opcional s1_entrada)."""
    p0 = p0 or ParametrosAM2()
    s1e = medicoes["s1_entrada"].to_numpy() if "s1_entrada" in medicoes else None
    y = medicoes["metano_nm3"].to_numpy()
    escala = max(float(np.mean(y)), 1.0)

    def res(theta):
        p = replace(p0, **dict(zip(nomes, np.exp(theta))))
        sim = simular(p, planta, medicoes["vazao_m3"].to_numpy(), s1e)
        return (sim["metano_nm3"].to_numpy() - y) / escala

    th0 = np.log([getattr(p0, k) for k in nomes])
    r = least_squares(res, th0, bounds=(th0 - 1.5, th0 + 1.5), x_scale=1.0, max_nfev=60)
    p = replace(p0, **dict(zip(nomes, np.exp(r.x))))
    resid = r.fun * escala
    return p, {"erro_medio_pct": float(np.mean(np.abs(resid)) / escala * 100), "sigma_nm3": float(np.std(resid, ddof=1)),
               "sigma_rel": float(np.std(resid, ddof=1) / escala),
               "parametros": {k: float(getattr(p, k)) for k in nomes}, "convergiu": bool(r.success)}


def prever(p: ParametrosAM2, planta: Planta, historico_vazao: np.ndarray, futura_vazao: np.ndarray,
           sigma_param: float = 0.08, sigma_obs_rel: float = 0.0, n: int = 60, seed: int = 0) -> pd.DataFrame:
    """Faixa de previsão do metano: incerteza dos parâmetros (lognormal) e do ruído de medição.

    Simula o histórico para chegar ao estado atual e segue com a alimentação futura.
    """
    rng = np.random.default_rng(seed)
    toda = np.concatenate([historico_vazao, futura_vazao])
    h0 = len(historico_vazao)
    trajs = []
    for _ in range(n):
        pk = replace(p, **{k: getattr(p, k) * float(np.exp(rng.normal(0, sigma_param))) for k in PARAMS_CALIBRAVEIS})
        s = simular(pk, planta, toda)["metano_nm3"].to_numpy()[h0:]
        trajs.append(np.maximum(s * (1 + rng.normal(0, sigma_obs_rel, len(s))), 0.0))
    T = np.array(trajs)
    return pd.DataFrame({"dia": np.arange(h0, h0 + len(futura_vazao)), "p10": np.quantile(T, 0.1, axis=0),
                         "p50": np.quantile(T, 0.5, axis=0), "p90": np.quantile(T, 0.9, axis=0)})


def volume_garantido(previsao: pd.DataFrame) -> dict:
    """Volume do período que a planta entrega com 90% de chance (soma dos P10 diários, conservador)."""
    return {"p10_total_nm3": float(previsao["p10"].sum()), "p50_total_nm3": float(previsao["p50"].sum()),
            "fracao_garantida": float(previsao["p10"].sum() / max(previsao["p50"].sum(), 1e-9))}


def alerta_acidificacao(sim: pd.DataFrame, limite_agv: float = 40.0) -> list[int]:
    """Dias em que os ácidos voláteis passam do limite (risco de o reator azedar)."""
    return sim.index[sim["agv"] > limite_agv].tolist()


def medicoes_demo(dias: int = 120, seed: int = 2, planta: Planta | None = None) -> tuple[pd.DataFrame, ParametrosAM2]:
    """Medições fictícias de uma planta 'real' com parâmetros diferentes do padrão, mais ruído."""
    planta = planta or Planta()
    rng = np.random.default_rng(seed)
    verdade = replace(ParametrosAM2(), mu1max=1.05, mu2max=0.62, k6=520.0)
    vazao = 1000 * (1 + 0.1 * np.sin(np.arange(dias) / 9)) * (1 + rng.normal(0, 0.03, dias))
    s1e = 25 * (1 + rng.normal(0, 0.05, dias))
    sim = simular(verdade, planta, vazao, s1e)
    med = pd.DataFrame({"dia": np.arange(dias), "vazao_m3": vazao, "s1_entrada": s1e,
                        "metano_nm3": sim["metano_nm3"] * (1 + rng.normal(0, 0.03, dias))})
    return med, verdade
