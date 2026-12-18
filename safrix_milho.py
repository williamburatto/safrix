"""Usina de etanol de milho: plano da semana, faixa de margem e compra de grão.

É a primeira planta fora da cana. A lógica é a mesma (o que produzir com a
matéria-prima disponível), com três diferenças que valem dinheiro:

- o milho é comprado o ano todo, então a hora de comprar é uma decisão;
- além do etanol saem DDGS (ração) e óleo de milho;
- a caldeira queima biomassa comprada (cavaco de eucalipto), que pode faltar.

Todos os valores padrão são HIPÓTESES de demonstração (ver premissas.py).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from safrix_previsao import ModeloPreco

KG_SACA = 60.0


@dataclass
class UsinaMilho:
    nome: str = "Usina de milho (demonstração)"
    milho_t_dia: float = 1_500.0          # capacidade de moagem
    dias_semana: int = 7
    etanol_l_por_t: float = 420.0         # rendimento industrial
    ddgs_kg_por_t: float = 290.0
    oleo_kg_por_t: float = 18.0
    desidratacao_m3_dia: float = 300.0    # limite de produção de anidro
    cavaco_t_por_t_milho: float = 0.30    # biomassa da caldeira
    estoque_milho_t: float = 4_000.0
    estoque_cavaco_t: float = 4_000.0
    contrato_anidro_min_m3: float = 600.0  # entrega mínima da semana


@dataclass
class PrecosMilho:
    milho_saca: float = 55.0          # R$ por saca de 60 kg
    hidratado_m3: float = 2_900.0
    anidro_m3: float = 3_150.0
    ddgs_t: float = 1_100.0
    oleo_t: float = 5_500.0
    cavaco_t: float = 180.0
    custo_desidratacao_m3: float = 40.0
    custo_variavel_t: float = 120.0   # enzimas, leveduras, químicos e energia por t de milho

    @property
    def milho_t(self) -> float:
        return self.milho_saca * 1000 / KG_SACA


def plano_semana(u: UsinaMilho, p: PrecosMilho) -> dict:
    """Programa linear da semana: quanto moer e quanto vira anidro ou hidratado.

    Variáveis: milho moído (t), anidro (m³), hidratado (m³).
    """
    cap = u.milho_t_dia * u.dias_semana
    rend = u.etanol_l_por_t / 1000                         # m³ por t
    co_por_t = (u.ddgs_kg_por_t / 1000 * p.ddgs_t + u.oleo_kg_por_t / 1000 * p.oleo_t
                - p.milho_t - p.custo_variavel_t - u.cavaco_t_por_t_milho * p.cavaco_t)
    c = -np.array([co_por_t, p.anidro_m3 - p.custo_desidratacao_m3, p.hidratado_m3])
    A_eq = [[rend, -1, -1]]
    A_ub = [[0, 1, 0]]
    b_ub = [u.desidratacao_m3_dia * u.dias_semana]
    lim = [(0, cap), (min(u.contrato_anidro_min_m3, b_ub[0]), None), (0, None)]
    r = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=[0], bounds=lim, method="highs")
    if not r.success:
        return {"status": "sem solução", "mensagem": r.message}
    milho, anidro, hidratado = r.x
    receitas = {"Etanol hidratado": hidratado * p.hidratado_m3,
                "Etanol anidro": anidro * (p.anidro_m3 - p.custo_desidratacao_m3),
                "DDGS (ração)": milho * u.ddgs_kg_por_t / 1000 * p.ddgs_t,
                "Óleo de milho": milho * u.oleo_kg_por_t / 1000 * p.oleo_t}
    custos = {"Milho": milho * p.milho_t, "Insumos e energia": milho * p.custo_variavel_t,
              "Cavaco da caldeira": milho * u.cavaco_t_por_t_milho * p.cavaco_t}
    cavaco_dia = u.milho_t_dia * u.cavaco_t_por_t_milho * milho / max(cap, 1e-9)
    return {"status": "otimo", "milho_t": milho, "anidro_m3": anidro, "hidratado_m3": hidratado,
            "ddgs_t": milho * u.ddgs_kg_por_t / 1000, "oleo_t": milho * u.oleo_kg_por_t / 1000,
            "receitas": receitas, "custos": custos,
            "margem": sum(receitas.values()) - sum(custos.values()),
            "milho_a_comprar_t": max(0.0, milho - u.estoque_milho_t),
            "cavaco_semana_t": milho * u.cavaco_t_por_t_milho,
            "dias_de_cavaco": u.estoque_cavaco_t / max(cavaco_dia, 1e-9),
            "ocupacao": milho / cap}


VOL_SEMANAL = {"milho_saca": 0.07, "hidratado_m3": 0.06, "anidro_m3": 0.06, "ddgs_t": 0.09, "oleo_t": 0.08, "cavaco_t": 0.05}


def cenarios_precos(base: PrecosMilho, n: int = 300, seed: int = 0, correlacao_milho_etanol: float = 0.5) -> list[PrecosMilho]:
    """Preços da semana sorteados em torno da base; milho e etanol andam juntos em parte."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        z_comum = rng.normal()
        choque = {}
        for k, v in VOL_SEMANAL.items():
            if k in ("milho_saca", "hidratado_m3", "anidro_m3"):
                rho = correlacao_milho_etanol
                z = np.sqrt(rho) * z_comum + np.sqrt(1 - rho) * rng.normal()
            else:
                z = rng.normal()
            choque[k] = getattr(base, k) * float(np.exp(v * z - v * v / 2))
        out.append(replace(base, **choque))
    return out


def faixa_margem(u: UsinaMilho, base: PrecosMilho, n: int = 300, seed: int = 0) -> dict:
    """Margem da semana em P10, P50 e P90, refazendo o plano em cada cenário de preços."""
    margens, etanol = [], []
    for pc in cenarios_precos(base, n, seed):
        r = plano_semana(u, pc)
        if r["status"] == "otimo":
            margens.append(r["margem"])
            etanol.append(r["receitas"]["Etanol hidratado"] + r["receitas"]["Etanol anidro"])
    m = np.array(margens)
    return {"p10": float(np.quantile(m, 0.1)), "p50": float(np.quantile(m, 0.5)), "p90": float(np.quantile(m, 0.9)),
            "receita_etanol_p10": float(np.quantile(etanol, 0.1)), "n": len(m)}


def lastro_cpr(faixa: dict, semanas: int = 4, desconto: float = 0.20) -> float:
    """Quanto da receita de etanol pode ir para uma CPR: P10 das próximas semanas, com desconto (hipótese)."""
    return faixa["receita_etanol_p10"] * semanas * (1 - desconto)


def historico_milho_demo(semanas: int = 156, seed: int = 11, base_saca: float = 55.0) -> np.ndarray:
    """Série semanal FICTÍCIA do preço da saca: safra e entressafra, mais ruído persistente."""
    rng = np.random.default_rng(seed)
    t = np.arange(semanas)
    saz = 0.08 * np.sin(2 * np.pi * (t - 10) / 52)
    res = np.zeros(semanas)
    for i in range(1, semanas):
        res[i] = 0.8 * res[i - 1] + rng.normal(0, 0.025)
    return base_saca * np.exp(saz + res)


def recomendar_compra(historico_saca: np.ndarray, semanas: int = 2, custo_carregar_semana: float = 0.002,
                      n: int = 2000, seed: int = 0) -> dict:
    """Comprar agora ou esperar? Compara o preço de hoje com o previsto (P50) em `semanas`.

    Esperar só compensa se a queda prevista for maior que o custo de carregar a decisão
    (juros, risco de faltar grão). A resposta vem com a chance de o preço subir.
    """
    m = ModeloPreco().ajustar(np.asarray(historico_saca))
    sims = m.simular(semanas, n, seed)[:, -1]
    hoje = float(historico_saca[-1])
    p50 = float(np.median(sims))
    variacao = p50 / hoje - 1
    chance_subir = float(np.mean(sims > hoje))
    comprar = variacao > -custo_carregar_semana * semanas
    return {"preco_hoje": hoje, "p50_futuro": p50, "variacao_prevista": variacao,
            "p10_futuro": float(np.quantile(sims, 0.1)), "p90_futuro": float(np.quantile(sims, 0.9)),
            "chance_de_subir": chance_subir, "comprar_agora": bool(comprar),
            "mensagem": (f"Comprar agora: preço previsto {variacao:+.1%} em {semanas} semanas "
                         f"({chance_subir:.0%} de chance de subir)." if comprar else
                         f"Esperar: preço previsto {variacao:+.1%} em {semanas} semanas "
                         f"({1 - chance_subir:.0%} de chance de cair)."),
            "semanas": semanas}


def alertas(plano: dict, dias_minimos_cavaco: float = 14.0) -> list[dict]:
    """Avisos da semana, em ordem de urgência."""
    out = []
    if plano.get("dias_de_cavaco", 99) < dias_minimos_cavaco:
        out.append({"nivel": "urgente", "titulo": f"Cavaco da caldeira: {plano['dias_de_cavaco']:.0f} dias",
                    "texto": "Fechar contrato de biomassa esta semana para não parar a usina."})
    if plano.get("milho_a_comprar_t", 0) > 0:
        out.append({"nivel": "atencao", "titulo": f"Comprar {plano['milho_a_comprar_t']:,.0f} t de milho".replace(",", "."),
                    "texto": "O estoque não cobre a moagem planejada da semana."})
    return out
