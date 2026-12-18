"""Previsão de preços e plano robusto ao risco.

1. `ModeloPreco`: log do preço = nível + sazonalidade anual (harmônicos) +
   resíduo AR(1). Simples, transparente e testável; prevê mediana e quantis
   por simulação.
2. `backtest`: origem móvel; compara o erro do modelo com o do método
   ingênuo (repetir o último preço) e mede a cobertura do intervalo de 80%.
   O modelo só deve ser usado onde ganha do ingênuo.
3. `plano_robusto`: escolhe o plano de mix que maximiza a receita esperada
   menos uma penalidade pelo pior caso (CVaR de 10%), avaliando cada plano
   candidato em todos os cenários de preço. É o "plano da safra robusto ao
   risco" do roteiro.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np
import pandas as pd

from safrix_otimizador import otimizar_mix, valores_unitarios
from safrix_parametros import Custos, Precos, Usina
from safrix_regulatorio import carregar_regras

PRODUTOS_PRECO = ["acucar_t", "anidro_m3", "hidratado_m3", "cbio"]


def gerar_historico(semanas: int = 156, seed: int = 4, base: Precos | None = None) -> pd.DataFrame:
    """Série semanal fictícia com sazonalidade e choques, para demonstração e testes."""
    base = base or Precos()
    rng = np.random.default_rng(seed)
    t = np.arange(semanas)
    dados = {"semana": t}
    amp = {"acucar_t": 0.06, "anidro_m3": 0.10, "hidratado_m3": 0.12, "cbio": 0.15}
    vol = {"acucar_t": 0.025, "anidro_m3": 0.03, "hidratado_m3": 0.035, "cbio": 0.06}
    for k in PRODUTOS_PRECO:
        e = np.zeros(semanas)
        for i in range(1, semanas):
            e[i] = 0.85 * e[i - 1] + rng.normal(0, vol[k])
        dados[k] = getattr(base, k) * np.exp(amp[k] * np.sin(2 * np.pi * (t - 8) / 52) + e)
    return pd.DataFrame(dados)


def _desenho(t: np.ndarray, harm: int) -> np.ndarray:
    cols = [np.ones_like(t, dtype=float)]
    for h in range(1, harm + 1):
        cols += [np.sin(2 * np.pi * h * t / 52), np.cos(2 * np.pi * h * t / 52)]
    return np.column_stack(cols)


@dataclass
class ModeloPreco:
    harmonicos: int = 1
    beta: np.ndarray | None = None
    phi: float = 0.0
    sigma: float = 0.0
    ultimo_t: int = 0
    ultimo_res: float = 0.0

    def ajustar(self, precos: np.ndarray) -> "ModeloPreco":
        y = np.log(np.asarray(precos, dtype=float))
        t = np.arange(len(y))
        X = _desenho(t, self.harmonicos)
        self.beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ self.beta
        self.phi = float(np.clip(np.dot(r[1:], r[:-1]) / max(np.dot(r[:-1], r[:-1]), 1e-12), -0.99, 0.99))
        e = r[1:] - self.phi * r[:-1]
        self.sigma = float(np.std(e, ddof=1)) if len(e) > 2 else 0.05
        self.ultimo_t, self.ultimo_res = len(y) - 1, float(r[-1])
        return self

    def simular(self, h: int, n: int = 2000, seed: int = 0) -> np.ndarray:
        """Trajetórias futuras (n x h) em R$."""
        rng = np.random.default_rng(seed)
        tf = np.arange(self.ultimo_t + 1, self.ultimo_t + h + 1)
        base = _desenho(tf, self.harmonicos) @ self.beta
        res = np.full(n, self.ultimo_res)
        out = np.empty((n, h))
        for j in range(h):
            res = self.phi * res + rng.normal(0, self.sigma, n)
            out[:, j] = np.exp(base[j] + res)
        return out

    def prever(self, h: int = 4, quantis=(0.1, 0.5, 0.9), n: int = 2000, seed: int = 0) -> pd.DataFrame:
        sims = self.simular(h, n, seed)
        return pd.DataFrame({f"q{int(q * 100)}": np.quantile(sims, q, axis=0) for q in quantis},
                            index=pd.Index(range(1, h + 1), name="semanas_a_frente"))


def backtest(serie: np.ndarray, inicio: int = 104, h: int = 4, harmonicos: int = 1) -> dict:
    """Origem móvel: erro percentual absoluto médio do modelo x ingênuo e cobertura de 80%."""
    serie = np.asarray(serie, dtype=float)
    em, en, cob, n = [], [], [], 0
    for o in range(inicio, len(serie) - h):
        m = ModeloPreco(harmonicos).ajustar(serie[: o + 1])
        p = m.prever(h, (0.1, 0.5, 0.9), n=600, seed=o)
        real = serie[o + 1: o + h + 1]
        em.append(np.abs(p["q50"].to_numpy() / real - 1))
        en.append(np.abs(serie[o] / real - 1))
        cob.append((real >= p["q10"].to_numpy()) & (real <= p["q90"].to_numpy()))
        n += 1
    em, en, cob = np.array(em), np.array(en), np.array(cob)
    return {"origens": n, "mape_modelo": em.mean(axis=0), "mape_ingenuo": en.mean(axis=0),
            "cobertura_80": float(cob.mean()), "ganha_do_ingenuo": bool(em.mean() < en.mean())}


# ---------------------------------------------------------------------------
# Plano robusto
# ---------------------------------------------------------------------------
def cenarios_previstos(historico: pd.DataFrame, base: Precos | None = None, h: int = 4, n: int = 200,
                       seed: int = 1) -> list[Precos]:
    """Cenários de preço da semana h à frente, cada produto pelo seu modelo (correlação comum aproximada)."""
    base = base or Precos()
    sims = {k: ModeloPreco().ajustar(historico[k].to_numpy()).simular(h, n, seed + i)[:, -1]
            for i, k in enumerate(PRODUTOS_PRECO)}
    # ordena açúcar e etanol pelo mesmo choque comum para preservar a correlação positiva entre eles
    ordem = np.argsort(sims["hidratado_m3"])
    for k in ("anidro_m3", "acucar_t"):
        sims[k] = np.sort(sims[k])[np.argsort(ordem)]
    out = []
    for j in range(n):
        d = base.dict()
        for k in PRODUTOS_PRECO:
            d[k] = float(sims[k][j])
        out.append(Precos(**d))
    return out


@dataclass
class _Plano:
    quantidades: dict
    mix_acucar: float


def _receita(q: dict, v: dict) -> float:
    return float(sum(q[k] * v[k] for k in q if k in v))


def plano_robusto(usina: Usina, cenarios: list[Precos], custos: Custos | None = None, regras=None,
                  aversao: float = 0.5, alfa: float = 0.10) -> dict:
    """Maximiza E[receita] - aversao x (E[receita] - CVaR_alfa) sobre planos candidatos.

    Candidatos: o plano ótimo nos preços medianos e misturas entre o plano "mais açúcar" e o
    "mais etanol". aversao=0 escolhe pela média; aversao=1, só pelo pior 10%.
    """
    custos = custos or Custos()
    if regras is None:
        regras, _ = carregar_regras()
    vals = [valores_unitarios(usina, p, custos, regras) for p in cenarios]
    med = Precos(**{k: float(np.median([getattr(p, k) for p in cenarios])) for k in Precos().dict()})
    # Dois planos de canto (mais açúcar / mais etanol) e misturas entre eles: combinações convexas
    # de planos viáveis continuam viáveis (restrições lineares), o que dá uma fronteira de proteção.
    base_plano = otimizar_mix(usina, med, custos, regras)
    caro = copy.copy(med); caro.acucar_t = med.acucar_t * 1.3
    barato = copy.copy(med); barato.acucar_t = med.acucar_t * 0.7
    pa, pe = otimizar_mix(usina, caro, custos, regras), otimizar_mix(usina, barato, custos, regras)
    candidatos = {"mediana": base_plano}
    for w in np.linspace(0, 1, 11):
        q = {k: w * pa.quantidades[k] + (1 - w) * pe.quantidades[k] for k in pa.quantidades}
        candidatos[f"mistura_{int(round(w * 100))}"] = _Plano(q, w * pa.mix_acucar + (1 - w) * pe.mix_acucar)
    linhas = []
    for nome, r in candidatos.items():
        rec = np.array([_receita(r.quantidades, v) for v in vals])
        corte = np.quantile(rec, alfa)
        cvar = float(rec[rec <= corte].mean())
        media = float(rec.mean())
        linhas.append({"plano": nome, "media": media, "cvar": cvar, "p10": float(corte),
                       "objetivo": media - aversao * (media - cvar), "mix_acucar": r.mix_acucar})
    tab = pd.DataFrame(linhas).sort_values("objetivo", ascending=False).reset_index(drop=True)
    melhor = tab.iloc[0]
    ref = tab[tab["plano"] == "mediana"].iloc[0]
    return {"plano": candidatos[melhor["plano"]], "tabela": tab,
            "ganho_cauda_vs_mediana": float(melhor["cvar"] - ref["cvar"]),
            "custo_na_media_vs_mediana": float(ref["media"] - melhor["media"])}
