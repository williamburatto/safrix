"""Consórcio de biometano: quanto gás um grupo de plantas pode prometer.

Na rede paulista a distribuidora conecta plantas pela TUSD-Verde e a ARSESP
dá prioridade a fornecedores ou consórcios que oferecem um volume mínimo
(50 mil Nm³/dia, ver premissas.py). Poucas plantas chegam lá sozinhas, e
prometer mais do que se entrega gera penalidade.

Este módulo:
1. prevê, com o gêmeo do biodigestor, a faixa de metano de cada planta;
2. escolhe, por programação inteira, o menor grupo de plantas cuja soma
   GARANTIDA (soma dos P10, conservadora) atinge a meta;
3. monta a proposta para a chamada pública da distribuidora.

A soma dos P10 é mais conservadora que o P10 da soma: se as plantas não
falham juntas, o grupo entrega mais do que isso com 90% de chance.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import milp, LinearConstraint, Bounds

from safrix_biodigestor import ParametrosAM2, Planta, prever, simular

META_ARSESP_NM3_DIA = 50_000.0


@dataclass
class PlantaBiogas:
    nome: str
    fonte: str
    escala: float = 1.0                     # múltiplo da planta de referência (volume e vazão)
    vazao_ref_m3_dia: float = 1_000.0
    parametros: ParametrosAM2 = field(default_factory=ParametrosAM2)
    sigma_param: float = 0.08
    sigma_obs_rel: float = 0.03

    @property
    def planta(self) -> Planta:
        return Planta(volume_m3=20_000.0 * self.escala)

    def vazao(self, dias: int, seed: int = 0) -> np.ndarray:
        rng = np.random.default_rng(seed)
        v = self.vazao_ref_m3_dia * self.escala * (1 + 0.05 * np.sin(np.arange(dias) / 9))
        return v * (1 + rng.normal(0, 0.02, dias))


def metano_referencia(dias: int = 60) -> float:
    """Metano médio (Nm³/dia) da planta de referência em regime, para dimensionar a escala."""
    s = simular(ParametrosAM2(), Planta(), np.full(dias, 1_000.0))
    return float(s["metano_nm3"].iloc[-10:].mean())


def plantas_demo() -> list[PlantaBiogas]:
    """Quatro plantas FICTÍCIAS do noroeste paulista, dimensionadas para cerca de 21, 16, 13 e 10 mil Nm³/dia."""
    ref = metano_referencia()
    alvo = [("Usina A", "vinhaça", 21_000), ("Usina B", "vinhaça e torta de filtro", 16_000),
            ("Aterro C", "aterro sanitário", 13_000), ("Usina D", "vinhaça", 10_000)]
    sig = {"vinhaça": 0.08, "vinhaça e torta de filtro": 0.09, "aterro sanitário": 0.05}
    return [PlantaBiogas(n, f, escala=a / ref, sigma_param=sig[f]) for n, f, a in alvo]


def prever_plantas(plantas: list[PlantaBiogas], dias_historico: int = 60, dias_futuro: int = 30,
                   n: int = 40, seed: int = 0) -> pd.DataFrame:
    """Faixa média diária de cada planta nos próximos `dias_futuro` dias (Nm³/dia)."""
    linhas = []
    for i, pl in enumerate(plantas):
        v = pl.vazao(dias_historico + dias_futuro, seed + i)
        prev = prever(pl.parametros, pl.planta, v[:dias_historico], v[dias_historico:],
                      sigma_param=pl.sigma_param, sigma_obs_rel=pl.sigma_obs_rel, n=n, seed=seed + 10 * i)
        linhas.append({"planta": pl.nome, "fonte": pl.fonte, "p10": float(prev["p10"].mean()),
                       "p50": float(prev["p50"].mean()), "p90": float(prev["p90"].mean())})
    df = pd.DataFrame(linhas)
    df["fracao_garantida"] = df["p10"] / df["p50"]
    return df


def montar_consorcio(tabela: pd.DataFrame, meta_nm3_dia: float = META_ARSESP_NM3_DIA) -> dict:
    """Menor grupo de plantas cuja soma dos P10 atinge a meta; no empate, o de maior volume garantido."""
    n = len(tabela)
    p10 = tabela["p10"].to_numpy()
    sozinhas = tabela.loc[tabela["p10"] >= meta_nm3_dia, "planta"].tolist()
    if p10.sum() < meta_nm3_dia:
        return {"atinge": False, "selecionadas": tabela["planta"].tolist(), "garantido": float(p10.sum()),
                "provavel": float(tabela["p50"].sum()), "meta": meta_nm3_dia,
                "falta": float(meta_nm3_dia - p10.sum()), "sozinhas": sozinhas,
                "mensagem": f"Mesmo com todas as plantas faltam {meta_nm3_dia - p10.sum():,.0f} Nm³/dia garantidos.".replace(",", ".")}
    c = np.ones(n) - 1e-6 * p10 / max(p10.max(), 1)
    res = milp(c, constraints=LinearConstraint(p10.reshape(1, -1), meta_nm3_dia, np.inf),
               integrality=np.ones(n), bounds=Bounds(0, 1))
    y = np.round(res.x).astype(bool)
    sel = tabela.loc[y]
    gar = float(sel["p10"].sum())
    return {"atinge": True, "selecionadas": sel["planta"].tolist(), "garantido": gar,
            "provavel": float(sel["p50"].sum()), "meta": meta_nm3_dia, "folga": gar - meta_nm3_dia,
            "sozinhas": sozinhas,
            "mensagem": ("Nenhuma planta atinge a meta sozinha; o consórcio atinge." if not sozinhas else
                         "Há planta que atinge a meta sozinha; o consórcio aumenta a folga.")}


def proposta_distribuidora(cons: dict, tabela: pd.DataFrame, ponto_injecao: str = "a definir com a distribuidora",
                           meses: int = 12) -> dict:
    """Volumes por planta para a chamada pública: compromisso no P10, expectativa no P50."""
    sel = tabela[tabela["planta"].isin(cons["selecionadas"])]
    itens = [{"planta": r.planta, "fonte": r.fonte, "compromisso_nm3_dia": round(r.p10, -2),
              "expectativa_nm3_dia": round(r.p50, -2)} for r in sel.itertuples()]
    return {"consorcio": cons["selecionadas"], "ponto_injecao": ponto_injecao, "meses": meses,
            "compromisso_total_nm3_dia": round(sum(i["compromisso_nm3_dia"] for i in itens), -2),
            "expectativa_total_nm3_dia": round(sum(i["expectativa_nm3_dia"] for i in itens), -2),
            "itens": itens,
            "medicao": "Leituras assinadas por medidor em cada planta e no ponto de injeção (módulo medicao).",
            "observacao": "Compromisso = soma dos P10 de cada planta (90% de chance por planta; conservador para o grupo)."}


def proposta_markdown(prop: dict) -> str:
    fmt = lambda v: f"{v:,.0f}".replace(",", ".")
    linhas = ["# Proposta de fornecimento de biometano", "",
              f"Consórcio: {', '.join(prop['consorcio'])}", f"Ponto de injeção: {prop['ponto_injecao']}",
              f"Prazo: {prop['meses']} meses", "",
              "| Planta | Fonte | Compromisso (Nm³/dia) | Expectativa (Nm³/dia) |", "|---|---|---:|---:|"]
    linhas += [f"| {i['planta']} | {i['fonte']} | {fmt(i['compromisso_nm3_dia'])} | {fmt(i['expectativa_nm3_dia'])} |"
               for i in prop["itens"]]
    linhas += [f"| **Total** | | **{fmt(prop['compromisso_total_nm3_dia'])}** | **{fmt(prop['expectativa_total_nm3_dia'])}** |",
               "", prop["observacao"], "", prop["medicao"]]
    return "\n".join(linhas)
